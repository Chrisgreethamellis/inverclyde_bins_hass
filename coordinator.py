"""Data coordinator for Inverclyde Bin Collections."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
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
    SERVER_HOST,
    UPDATE_INTERVAL_HOURS,
)

_LOGGER = logging.getLogger(__name__)

# curl flags that exactly replicate what a browser sends and what the server accepts.
# --http1.1        : forces HTTP/1.1, matching curl's default behaviour that works
# --tlsv1.2        : server uses TLS 1.2
# --compressed     : accept gzip (adds Accept-Encoding header)
# --silent         : no progress bar
# --max-time 30    : timeout
CURL_BASE = [
    "curl",
    "--http1.1",
    "--tlsv1.2",
    "--silent",
    "--compressed",
    "--max-time", "30",
    "--header", "Accept: application/json, text/javascript, */*; q=0.01",
    "--header", "Accept-Language: en-GB,en-US;q=0.9,en;q=0.8",
    "--header", f"Origin: https://{SERVER_HOST}",
    "--header", f"Referer: https://{SERVER_HOST}/noticeboard8/noticeboard.aspx",
    "--header", "X-Requested-With: XMLHttpRequest",
    "--header", "Sec-Fetch-Dest: empty",
    "--header", "Sec-Fetch-Mode: cors",
    "--header", "Sec-Fetch-Site: same-origin",
    "--header", (
        "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
    ),
]


async def _curl_post(url: str, body: str, label: str) -> Any:
    """
    POST body to url using a curl subprocess and return parsed JSON.
    Raises UpdateFailed on any error.

    We use curl rather than aiohttp because the Inverclyde IIS server resets
    connections from aiohttp's TLS client hello (likely due to TLS fingerprint
    differences), while curl — which we've verified works from inside the
    container — connects successfully.
    """
    cmd = CURL_BASE + [
        "--header", "Content-Type: application/json; charset=UTF-8",
        "--data-raw", body,
        url,
    ]
    _LOGGER.debug("[%s] curl POST %s  body=%s", label, url, body[:120])

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=35)
    except asyncio.TimeoutError as err:
        raise UpdateFailed(f"{label}: curl timed out") from err
    except FileNotFoundError as err:
        raise UpdateFailed(
            f"{label}: curl not found — ensure curl is installed in the container"
        ) from err
    except Exception as err:
        _LOGGER.exception("[%s] Unexpected subprocess error: %s", label, err)
        raise UpdateFailed(f"{label}: subprocess error — {err}") from err

    if proc.returncode != 0:
        stderr_text = stderr.decode(errors="replace").strip()
        _LOGGER.error("[%s] curl exit %d: %s", label, proc.returncode, stderr_text)
        raise UpdateFailed(f"{label}: curl exit {proc.returncode} — {stderr_text}")

    raw = stdout.decode(errors="replace").strip()
    _LOGGER.debug("[%s] curl response (first 200): %s", label, raw[:200])

    try:
        return json.loads(raw)
    except json.JSONDecodeError as err:
        _LOGGER.error("[%s] JSON decode failed. Raw response: %s", label, raw[:500])
        raise UpdateFailed(f"{label}: invalid JSON response") from err


def _is_garden_waste_season() -> bool:
    """Return True if today falls within the March-November brown bin season."""
    from datetime import date
    return 3 <= date.today().month <= 11


def _parse_bin_type_from_graphic(html: str) -> str:
    if not html:
        return "Unknown"
    alt_matches = re.findall(r'alt="Image of ([^"]+)"', html, re.IGNORECASE)
    if alt_matches:
        bins = [m.replace("a ", "").replace("an ", "").title() for m in alt_matches]
        # Brown bin is collected alongside the blue bin during March-November only.
        if any("blue" in b.lower() for b in bins) and _is_garden_waste_season():
            bins.append("Brown Bin")
        return " & ".join(bins)
    colours = re.findall(r'\b(blue|black|green|brown|grey|food|recycl)\w*\b', html, re.IGNORECASE)
    if colours:
        return " & ".join(sorted(set(c.title() for c in colours)))
    return "Unknown"


def _parse_collection_description(html: str) -> str:
    if not html:
        return ""
    text = re.sub(r"<[^>]+>", "", html)
    return re.sub(r"\s+", " ", text).strip()


class InverclydeCoordinator(DataUpdateCoordinator):
    """Coordinator to fetch bin collection data from Inverclyde Council."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN,
            update_interval=timedelta(hours=UPDATE_INTERVAL_HOURS),
        )
        self._postcode: str = entry.data[CONF_POSTCODE]

    async def _async_get_coordinates(self) -> tuple[float, float]:
        postcode = self._postcode.replace(" ", "").upper()
        body = json.dumps(
            {"searchId": SEARCH_ID, "filter": postcode, "startIndex": 0, "endIndex": 49},
            separators=(",", ":"),
        )
        data = await _curl_post(QUICKSEARCH_URL, body, "QuickSearch")
        results = data.get("d", {}).get("Data", [])
        if not results:
            raise UpdateFailed(f"No address results for '{self._postcode}'.")

        columns = {col["Name"]: col["Value"] for col in results[0].get("Columns", [])}
        easting, northing = columns.get("E"), columns.get("N")
        if easting is None or northing is None:
            raise UpdateFailed("QuickSearch result contained no coordinates.")

        _LOGGER.debug(
            "Resolved %s → E=%.4f N=%.4f (%s)",
            self._postcode, easting, northing,
            columns.get("RESULTS", "").replace("\r\n", ", "),
        )
        return float(easting), float(northing)

    async def _async_get_bin_data(self, easting: float, northing: float) -> dict[str, Any]:
        # Browser sends unquoted-key JSON for this endpoint
        body = (
            f"{{localKnowledgeID:{LOCAL_KNOWLEDGE_ID},"
            f"overlayNo:{BIN_OVERLAY_NO},"
            f"x:{easting},"
            f"y:{northing}}}"
        )
        data = await _curl_post(LOCAL_KNOWLEDGE_URL, body, "LocalKnowledge")
        fmn = data.get("d", {}).get("FMNResults", [])
        if not fmn or not fmn[0].get("Items"):
            raise UpdateFailed("No bin collection data returned.")

        attrs = {a["Name"]: a.get("Value", "") for a in fmn[0]["Items"][0].get("Attributes", [])}
        _LOGGER.debug("Bin attrs: %s", {k: v[:60] if len(v) > 60 else v for k, v in attrs.items()})
        return attrs

    async def _async_update_data(self) -> dict[str, Any]:
        easting, northing = await self._async_get_coordinates()
        raw = await self._async_get_bin_data(easting, northing)
        return {
            "uplift_day": raw.get(ATTR_UPLIFT_DAY, "Unknown"),
            "next": {
                "date": raw.get(ATTR_TOP_BIN_DATE, "Unknown"),
                "bin_types": _parse_bin_type_from_graphic(raw.get(ATTR_TOP_BIN_GRAPHIC, "")),
                "description": _parse_collection_description(raw.get(ATTR_TOP_BIN_GRAPHIC, "")),
            },
            "following": {
                "date": raw.get(ATTR_BOTTOM_BIN_DATE, "Unknown"),
                "bin_types": _parse_bin_type_from_graphic(raw.get(ATTR_BOTTOM_BIN_GRAPHIC, "")),
                "description": _parse_collection_description(raw.get(ATTR_BOTTOM_BIN_GRAPHIC, "")),
            },
        }
