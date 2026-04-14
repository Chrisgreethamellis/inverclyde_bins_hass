"""Config flow for Inverclyde Bin Collections."""
from __future__ import annotations

import logging
import re
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_POSTCODE,
    DOMAIN,
    LOCAL_KNOWLEDGE_ID,
    LOCAL_KNOWLEDGE_URL,
    QUICKSEARCH_URL,
    SEARCH_ID,
    BIN_OVERLAY_NO,
)

_LOGGER = logging.getLogger(__name__)

HEADERS = {
    "Content-Type": "application/json; charset=UTF-8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "en-GB,en-US;q=0.9,en;q=0.8",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/146.0.0.0 Safari/537.36"
    ),
    "Origin": "https://maps.inverclyde.gov.uk",
    "Referer": "https://maps.inverclyde.gov.uk/noticeboard8/noticeboard.aspx",
    "X-Requested-With": "XMLHttpRequest",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}

# Basic UK postcode format validation
POSTCODE_RE = re.compile(
    r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.IGNORECASE
)


def _normalise_postcode(postcode: str) -> str:
    """Return the postcode in uppercase with no spaces."""
    return postcode.strip().replace(" ", "").upper()


class InverclydeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Inverclyde Bin Collections."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            postcode = user_input[CONF_POSTCODE].strip()

            if not POSTCODE_RE.match(postcode):
                errors[CONF_POSTCODE] = "invalid_postcode"
            else:
                normalised = _normalise_postcode(postcode)

                # Check we haven't already set up this postcode
                await self.async_set_unique_id(normalised)
                self._abort_if_unique_id_configured()

                # Validate the postcode returns bin data
                error = await self._async_validate_postcode(normalised)
                if error:
                    errors[CONF_POSTCODE] = error
                else:
                    return self.async_create_entry(
                        title=f"Bin Collections ({postcode.upper()})",
                        data={CONF_POSTCODE: normalised},
                    )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_POSTCODE): str,
                }
            ),
            errors=errors,
            description_placeholders={
                "example": "PA13 4PN",
            },
        )

    async def _async_validate_postcode(self, postcode: str) -> str | None:
        """
        Validate the postcode by running the two-step API lookup.
        Returns an error key string on failure, or None on success.
        """
        session = async_get_clientsession(self.hass)

        import json as _json
        # Step 1: QuickSearch — standard JSON body, charset=UTF-8
        qs_body = _json.dumps(
            {"searchId": SEARCH_ID, "filter": postcode, "startIndex": 0, "endIndex": 49},
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            async with session.post(
                QUICKSEARCH_URL,
                data=qs_body,
                headers=HEADERS,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except aiohttp.ClientError:
            return "cannot_connect"

        results = data.get("d", {}).get("Data", [])
        if not results:
            return "postcode_not_found"

        first = results[0]
        columns = {col["Name"]: col["Value"] for col in first.get("Columns", [])}
        easting = columns.get("E")
        northing = columns.get("N")
        if easting is None or northing is None:
            return "postcode_not_found"

        # Step 2: Bin overlay — non-standard unquoted-key body, exactly as the browser sends it
        lk_body = (
            f"{{localKnowledgeID:{LOCAL_KNOWLEDGE_ID},"
            f"overlayNo:{BIN_OVERLAY_NO},"
            f"x:{float(easting)},"
            f"y:{float(northing)}}}"
        ).encode("utf-8")
        try:
            async with session.post(
                LOCAL_KNOWLEDGE_URL,
                data=lk_body,
                headers=HEADERS,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except aiohttp.ClientError:
            return "cannot_connect"

        fmn = data.get("d", {}).get("FMNResults", [])
        if not fmn or not fmn[0].get("Items"):
            return "no_bin_data"

        return None
