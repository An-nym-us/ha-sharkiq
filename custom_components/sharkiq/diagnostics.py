"""Diagnostics for Shark IQ: what each vacuum reports, without anything that identifies it."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_AUTH0_REFRESH_TOKEN
from .coordinator import SharkIqConfigEntry, SharkVacuum
from .sharkiq_lib import SkegoxVacuum

REDACTED = "**REDACTED**"

TO_REDACT_ENTRY = {CONF_AUTH0_REFRESH_TOKEN, CONF_PASSWORD, CONF_USERNAME}

# Reported properties that identify the vacuum, its owner or its home.
TO_REDACT_PROPERTIES = {
    "DeviceTopicKey",
    "TimeZoneName",
    "User_Information",
    "WiFiModuleSerialNumber",
    "user_consent",
}

# Reported properties left out altogether: file names, maps and the cleaning schedule.
OMITTED_PROPERTIES = {
    "Schedule",
    "clean_report_summary",
    "fileList",
    "total_statistics",
}


def _redact_properties(properties: dict[str, Any]) -> dict[str, Any]:
    """Drop or blank the properties that identify the vacuum or its home."""
    return {
        name: REDACTED
        if name.removeprefix("GET_") in TO_REDACT_PROPERTIES or "serial" in name.lower()
        else value
        for name, value in properties.items()
        if name.removeprefix("GET_") not in OMITTED_PROPERTIES
    }


def _vacuum_diagnostics(sharkiq: SharkVacuum, online: bool) -> dict[str, Any]:
    """Describe one vacuum."""
    data: dict[str, Any] = {
        "service": "skegox" if isinstance(sharkiq, SkegoxVacuum) else "ayla",
        "model": sharkiq.vac_model_number or sharkiq.oem_model_number,
        "online": online,
        "error_code": sharkiq.error_code,
    }
    if isinstance(sharkiq, SkegoxVacuum):
        data["state"] = sharkiq.state.value
        data["job_active"] = sharkiq.job_active
        data["room_count"] = len(sharkiq.rooms)
        data["properties"] = _redact_properties(sharkiq.properties)
    else:
        data["properties"] = _redact_properties(
            {
                name: prop.get("value") if isinstance(prop, dict) else prop
                for name, prop in (getattr(sharkiq, "properties_full", None) or {}).items()
            }
        )
    return data


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, config_entry: SharkIqConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = config_entry.runtime_data
    return {
        "entry": async_redact_data(dict(config_entry.data), TO_REDACT_ENTRY),
        "last_update_success": coordinator.last_update_success,
        # Serial numbers are replaced by a position in the list.
        "vacuums": [
            _vacuum_diagnostics(sharkiq, coordinator.device_is_online(serial))
            for serial, sharkiq in coordinator.shark_vacs.items()
        ],
    }
