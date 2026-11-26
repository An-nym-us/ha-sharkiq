"""Shark IQ services."""

import probatio

from homeassistant.components.vacuum import DOMAIN as VACUUM_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, service

from .const import (
    ATTR_CLEAN_TYPE,
    ATTR_PASSES,
    ATTR_ROOMS,
    CLEAN_TYPE_DRY,
    CLEAN_TYPES,
    DOMAIN,
    MAX_PASSES,
)

SERVICE_CLEAN_ROOM = "clean_room"


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Set up services."""

    # Vacuum Services
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_CLEAN_ROOM,
        entity_domain=VACUUM_DOMAIN,
        schema={
            probatio.Required(ATTR_ROOMS): probatio.All(
                probatio.EnsureList(), probatio.NonEmpty(), [cv.string]
            ),
            probatio.Optional(ATTR_CLEAN_TYPE, default=CLEAN_TYPE_DRY): probatio.In(
                CLEAN_TYPES
            ),
            probatio.Optional(ATTR_PASSES, default=1): probatio.All(
                probatio.Coerce(int), probatio.Range(min=1, max=MAX_PASSES)
            ),
        },
        func="async_clean_room",
    )
