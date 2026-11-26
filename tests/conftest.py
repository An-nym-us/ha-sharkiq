"""Fixtures for the Shark IQ custom component tests.

Shark's services are replaced at the edge of the vendored library: the two
Auth0 token calls and the Ayla calls.  Everything in between runs for real.
"""

import base64
from collections.abc import Generator
import hashlib
import json
from unittest.mock import AsyncMock, MagicMock, patch
import urllib.parse

import pytest

from custom_components.sharkiq.sharkiq_lib import AylaApi, SharkIqVacuum, SkegoxApi
from custom_components.sharkiq.sharkiq_lib.auth0 import Auth0Client

EMAIL = "me@example.com"
AYLA_DSN = "AC000W000000099"
REDIRECT_URI = "com.sharkninja.shark://login.sharkninja.com/ios/com.sharkninja.shark/callback"


def make_id_token(email: str = EMAIL) -> str:
    """Build an unsigned id_token carrying an email claim."""

    def b64(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    return f"{b64({'alg': 'RS256'})}.{b64({'email': email})}.sig"


def login_url_params(login_url: str) -> dict[str, str]:
    """Return the query parameters of the sign-in link shown to the user."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(login_url).query)
    return {key: value[0] for key, value in query.items()}


def callback_for(login_url: str, code: str = "code-1") -> str:
    """Return the address Shark would redirect to after signing in with login_url."""
    state = login_url_params(login_url)["state"]
    return f"{REDIRECT_URI}?code={code}&state={state}"


def challenge_for(code_verifier: str) -> str:
    """Return the PKCE challenge that belongs to a verifier."""
    digest = hashlib.sha256(code_verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(mock_ayla: dict[str, AsyncMock], enable_custom_integrations: None) -> None:
    """Let Home Assistant load the component from custom_components.

    mock_ayla comes first so it outlives Home Assistant, which unloads entries on teardown.
    """


@pytest.fixture
def mock_exchange_code() -> Generator[AsyncMock]:
    """Auth0 code exchange: succeeds and issues refresh token r1."""
    with patch.object(
        Auth0Client,
        "exchange_code",
        AsyncMock(return_value={"id_token": make_id_token(), "refresh_token": "r1"}),
    ) as mock:
        yield mock


@pytest.fixture
def mock_refresh_tokens() -> Generator[AsyncMock]:
    """Auth0 token refresh: succeeds without rotating the refresh token."""
    with patch.object(
        Auth0Client,
        "refresh_tokens",
        AsyncMock(return_value={"id_token": make_id_token()}),
    ) as mock:
        yield mock


@pytest.fixture
def mock_ayla() -> Generator[dict[str, AsyncMock]]:
    """Shark's device services: Ayla accepts every id_token; neither service has devices."""

    async def token_sign_in(self: AylaApi, ayla_client) -> str:
        self._set_credentials(
            200, {"access_token": "ayla-a", "refresh_token": "ayla-r", "expires_in": 86400}
        )
        return "ayla-a"

    with (
        patch.object(AylaApi, "_ayla_token_sign_in", token_sign_in),
        patch.object(AylaApi, "async_list_devices", AsyncMock(return_value=[])) as devices,
        patch.object(AylaApi, "async_refresh_auth", AsyncMock()) as ayla_refresh,
        patch.object(AylaApi, "async_sign_out", AsyncMock()),
        patch.object(SkegoxApi, "async_get_devices", AsyncMock(return_value=[])) as skegox_devices,
    ):
        yield {"list_devices": devices, "refresh_auth": ayla_refresh, "skegox_devices": skegox_devices}


@pytest.fixture
def ayla_vacuum(mock_ayla: dict[str, AsyncMock]) -> Generator[MagicMock]:
    """Give the account one vacuum on the older Ayla service, so that service is polled."""
    vacuum = MagicMock(spec=SharkIqVacuum)
    vacuum.serial_number = AYLA_DSN
    vacuum.name = "Old Shark"
    vacuum.vac_model_number = "RV1001AE"
    vacuum.oem_model_number = "RV1001AE"
    vacuum.error_code = None
    vacuum.error_text = None
    vacuum.properties_full = {"GET_Battery_Capacity": {"value": 80}, "GET_Device_Serial_Num": {"value": "secret-serial"}}
    values = {"Battery_Capacity": 80, "RSSI": -61, "Robot_Room_List": "FLOOR1:Kitchen:Den"}
    vacuum.get_property_value.side_effect = lambda name: values.get(getattr(name, "value", name))
    mock_ayla["list_devices"].return_value = [{"dsn": AYLA_DSN, "connection_status": "Online"}]
    with patch.object(AylaApi, "async_get_devices", AsyncMock(return_value=[vacuum])):
        yield vacuum
