"""Shark IQ Constants."""

from datetime import timedelta
import logging

from homeassistant.const import Platform

LOGGER = logging.getLogger(__package__)

API_TIMEOUT = 20
PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.VACUUM]
DOMAIN = "sharkiq"
SHARK = "Shark"
UPDATE_INTERVAL = timedelta(seconds=30)
# Shortest time between two sign-ins through Auth0 after a token is refused.
SIGN_IN_RETRY_INTERVAL = timedelta(minutes=10)
# Vacuums on Shark's newer service: how often one is polled while it sits on its
# dock, and for how long after a command it is polled on every update.
SKEGOX_IDLE_INTERVAL = timedelta(minutes=2)
SKEGOX_ACTIVE_AFTER_COMMAND = timedelta(minutes=3)
# Loading devices from the newer service includes downloading the room map.
DEVICE_LOAD_TIMEOUT = 60

CONF_AUTH0_REFRESH_TOKEN = "auth0_refresh_token"
CONF_CALLBACK_URL = "callback_url"

ATTR_ROOMS = "rooms"
ATTR_CLEAN_TYPE = "clean_type"
ATTR_PASSES = "passes"

CLEAN_TYPE_DRY = "dry"
CLEAN_TYPE_WET = "wet"
CLEAN_TYPES = [CLEAN_TYPE_DRY, CLEAN_TYPE_WET]
MAX_PASSES = 2

SHARKIQ_REGION_EUROPE = "europe"
SHARKIQ_REGION_ELSEWHERE = "elsewhere"
SHARKIQ_REGION_DEFAULT = SHARKIQ_REGION_ELSEWHERE
SHARKIQ_REGION_OPTIONS = [SHARKIQ_REGION_EUROPE, SHARKIQ_REGION_ELSEWHERE]
