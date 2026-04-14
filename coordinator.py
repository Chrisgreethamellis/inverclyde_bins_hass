"""Data coordinator for Inverclyde Bin Collections."""
from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    ATTR_BOTTOM_BIN_DATE,
    ATTR_BOTTOM_BIN_GRAPHIC,
    ATTR_TOP_BIN_DATE,
    ATTR_TOP_BIN_GRAPHIC,
    ATTR_UPLIFT_DAY,
    BIN_OVERLAY_NO,
    CONF_POSTCODE,
    DOMAIN,
    LOCAL_KNOWLEDGE_ID,
    LOCAL_KNOWLEDGE_URL,
    QUICKSEARCH_URL,
    SEARCH_ID,
    UPDATE_INTERVAL_HOURS,
)

_LOGGER = logging.getLogger(__name__)

HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Origin": "https://maps.inverclyde.gov.uk",
    "Referer": "https://maps.inverclyde.gov.uk/noticeboard8/noticeboard.aspx",
    "X-Requested-With": "XMLHttpRequest",
}


def _parse_bin_type_from_graphic(html: str) -> str:
    """Extract a human-readable bin type description from the HTML graphic field."""
    if not html:
        return "Unknown"

    # Look for alt text on images like 'Image of a blue bin'
    alt_matches = re.findall(r'alt="Image of ([^"]+)"', html, re.IGNORECASE)
    if alt_matches:
        bin_types = [m.replace("a ", "").replace("an ", "").title() for m in alt_matches]
        return " & ".join(bin_types)

    # Fallback: look for colour keywords
    colours = re.findall(r'\b(blue|black|green|brown|grey|food|recycl)\w*\b', html, re.IGNORECASE)
    if colours:
        return " & ".join(sorted(set(c.title() for c in colours)))

    return "Unknown"


def _parse_collection_description(html: str) -> str:
    """Extract the plain-text collection description from the HTML graphic field."""
    if not html:
        return ""
    # Strip HTML tags
    text = re.sub(r"<[^>]+>", "", html)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


class InverclydeCoordinator(DataUpdateCoordinator):
    """Coordinator to fetch bin collection data from Inverclyde Council."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(hours=UPDATE_INTERVAL_HOURS),
        )
        self._postcode: str = entry.data[CONF_POSTCODE]
        self._session = async_get_clientsession(hass)

    async def _async_get_coordinates(self) -> tuple[float, float]:
        """Resolve a postcode to British National Grid coordinates via QuickSearch."""
        # Normalise postcode: remove spaces and uppercase
        postcode = self._postcode.replace(" ", "").upper()

        payload = {
            "searchId": SEARCH_ID,
            "filter": postcode,
            "startIndex": 0,
            "endIndex": 49,
        }

        try:
            async with self._session.post(
                QUICKSEARCH_URL, json=payload, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=30)
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Error contacting QuickSearch API: {err}") from err

        results = data.get("d", {}).get("Data", [])
        if not results:
            raise UpdateFailed(
                f"No address results found for postcode '{self._postcode}'. "
                "Please check the postcode is within the Inverclyde council area."
            )

        # Use the first result's coordinates
        first = results[0]
        columns = {col["Name"]: col["Value"] for col in first.get("Columns", [])}
        easting = columns.get("E")
        northing = columns.get("N")

        if easting is None or northing is None:
            raise UpdateFailed("QuickSearch returned a result but no coordinates were found.")

        _LOGGER.debug(
            "Resolved postcode %s to E=%.4f, N=%.4f (address: %s)",
            self._postcode,
            easting,
            northing,
            columns.get("RESULTS", "").replace("\r\n", ", "),
        )
        return float(easting), float(northing)

    async def _async_get_bin_data(self, easting: float, northing: float) -> dict[str, Any]:
        """Fetch bin collection data for the given coordinates."""
        # NOTE: The API expects the payload without quoted keys (non-standard JSON)
        # but aiohttp serialises to valid JSON which the server also accepts.
        payload = {
            "localKnowledgeID": LOCAL_KNOWLEDGE_ID,
            "overlayNo": BIN_OVERLAY_NO,
            "x": easting,
            "y": northing,
        }

        try:
            async with self._session.post(
                LOCAL_KNOWLEDGE_URL, json=payload, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=30)
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Error contacting LocalKnowledge API: {err}") from err

        fmn = data.get("d", {}).get("FMNResults", [])
        if not fmn:
            raise UpdateFailed(
                "No bin collection data returned. The postcode may not have "
                "bin data available or the service may be temporarily unavailable."
            )

        items = fmn[0].get("Items", [])
        if not items:
            raise UpdateFailed("Bin collection overlay returned no items.")

        attributes_raw = items[0].get("Attributes", [])
        attributes = {attr["Name"]: attr.get("Value", "") for attr in attributes_raw}

        _LOGGER.debug("Raw bin attributes: %s", {k: v[:60] if isinstance(v, str) and len(v) > 60 else v for k, v in attributes.items()})
        return attributes

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch latest bin collection data."""
        easting, northing = await self._async_get_coordinates()
        raw = await self._async_get_bin_data(easting, northing)

        next_date = raw.get(ATTR_TOP_BIN_DATE, "Unknown")
        next_bins = _parse_bin_type_from_graphic(raw.get(ATTR_TOP_BIN_GRAPHIC, ""))
        next_description = _parse_collection_description(raw.get(ATTR_TOP_BIN_GRAPHIC, ""))

        following_date = raw.get(ATTR_BOTTOM_BIN_DATE, "Unknown")
        following_bins = _parse_bin_type_from_graphic(raw.get(ATTR_BOTTOM_BIN_GRAPHIC, ""))
        following_description = _parse_collection_description(raw.get(ATTR_BOTTOM_BIN_GRAPHIC, ""))

        uplift_day = raw.get(ATTR_UPLIFT_DAY, "Unknown")

        return {
            "uplift_day": uplift_day,
            "next": {
                "date": next_date,
                "bin_types": next_bins,
                "description": next_description,
            },
            "following": {
                "date": following_date,
                "bin_types": following_bins,
                "description": following_description,
            },
        }
