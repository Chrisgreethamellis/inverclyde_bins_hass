"""Config flow for Inverclyde Bin Collections."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import (
    BIN_OVERLAY_NO,
    CONF_POSTCODE,
    DOMAIN,
    LOCAL_KNOWLEDGE_ID,
    LOCAL_KNOWLEDGE_URL,
    QUICKSEARCH_URL,
    SEARCH_ID,
    SERVER_HOST,
)

_LOGGER = logging.getLogger(__name__)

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

POSTCODE_RE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.IGNORECASE)


def _normalise_postcode(postcode: str) -> str:
    return postcode.strip().replace(" ", "").upper()


async def _curl_post(url: str, body: str, label: str):
    """Returns (parsed_json, None) or (None, error_key)."""
    cmd = CURL_BASE + [
        "--header", "Content-Type: application/json; charset=UTF-8",
        "--data-raw", body,
        url,
    ]
    _LOGGER.debug("[%s] curl POST %s", label, url)
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=35)
    except asyncio.TimeoutError:
        _LOGGER.error("[%s] curl timed out", label)
        return None, "cannot_connect"
    except FileNotFoundError:
        _LOGGER.error("[%s] curl not found in container", label)
        return None, "cannot_connect"
    except Exception as err:
        _LOGGER.exception("[%s] subprocess error: %s", label, err)
        return None, "cannot_connect"

    if proc.returncode != 0:
        _LOGGER.error("[%s] curl exit %d: %s", label, proc.returncode,
                      stderr.decode(errors="replace").strip())
        return None, "cannot_connect"

    raw = stdout.decode(errors="replace").strip()
    try:
        return json.loads(raw), None
    except json.JSONDecodeError:
        _LOGGER.error("[%s] bad JSON: %s", label, raw[:300])
        return None, "cannot_connect"


class InverclydeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Inverclyde Bin Collections."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            postcode = user_input[CONF_POSTCODE].strip()
            if not POSTCODE_RE.match(postcode):
                errors[CONF_POSTCODE] = "invalid_postcode"
            else:
                normalised = _normalise_postcode(postcode)
                await self.async_set_unique_id(normalised)
                self._abort_if_unique_id_configured()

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
            data_schema=vol.Schema({vol.Required(CONF_POSTCODE): str}),
            errors=errors,
            description_placeholders={"example": "PA13 4PN"},
        )

    async def _async_validate_postcode(self, postcode: str) -> str | None:
        # Step 1: QuickSearch
        qs_body = json.dumps(
            {"searchId": SEARCH_ID, "filter": postcode, "startIndex": 0, "endIndex": 49},
            separators=(",", ":"),
        )
        qs_data, err = await _curl_post(QUICKSEARCH_URL, qs_body, "QuickSearch")
        if err:
            return err

        results = (qs_data or {}).get("d", {}).get("Data", [])
        if not results:
            return "postcode_not_found"

        columns = {col["Name"]: col["Value"] for col in results[0].get("Columns", [])}
        easting, northing = columns.get("E"), columns.get("N")
        if easting is None or northing is None:
            return "postcode_not_found"

        # Step 2: Bin overlay
        lk_body = (
            f"{{localKnowledgeID:{LOCAL_KNOWLEDGE_ID},"
            f"overlayNo:{BIN_OVERLAY_NO},"
            f"x:{float(easting)},"
            f"y:{float(northing)}}}"
        )
        lk_data, err = await _curl_post(LOCAL_KNOWLEDGE_URL, lk_body, "LocalKnowledge")
        if err:
            return err

        fmn = (lk_data or {}).get("d", {}).get("FMNResults", [])
        if not fmn or not fmn[0].get("Items"):
            return "no_bin_data"

        return None
