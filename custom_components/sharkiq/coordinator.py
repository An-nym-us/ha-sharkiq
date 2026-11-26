"""Data update coordinator for shark iq vacuums."""

import asyncio
import time
from typing import override

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    API_TIMEOUT,
    DOMAIN,
    LOGGER,
    SIGN_IN_RETRY_INTERVAL,
    SKEGOX_ACTIVE_AFTER_COMMAND,
    SKEGOX_IDLE_INTERVAL,
    UPDATE_INTERVAL,
)
from .sharkiq_lib import (
    AylaApi,
    SharkIqAuthError,
    SharkIqAuthExpiringError,
    SharkIqNotAuthedError,
    SharkIqReauthRequiredError,
    SharkIqVacuum,
    SkegoxApiError,
    SkegoxVacuum,
    VacuumState,
)

type SharkIqConfigEntry = ConfigEntry[SharkIqUpdateCoordinator]
type SharkVacuum = SharkIqVacuum | SkegoxVacuum

AUTH_ERRORS = (SharkIqAuthError, SharkIqNotAuthedError, SharkIqAuthExpiringError)

# Allowance for the poll timer firing a little early.
POLL_SLACK = 5


class SharkIqUpdateCoordinator(DataUpdateCoordinator[bool]):
    """Define a wrapper class to update Shark IQ data.

    An account's vacuums can be on Shark's older Ayla service, on its newer
    service, or split across both.  Each kind is polled its own way.
    """

    config_entry: SharkIqConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: SharkIqConfigEntry,
        ayla_api: AylaApi,
        shark_vacs: list[SharkVacuum],
    ) -> None:
        """Set up the SharkIqUpdateCoordinator class."""
        self.ayla_api = ayla_api
        self.shark_vacs: dict[str, SharkVacuum] = {
            sharkiq.serial_number: sharkiq for sharkiq in shark_vacs
        }
        self._online_dsns: set[str] = set()
        self._last_sign_in_attempt: float | None = None
        # Vacuums on the newer service arrive with their state loaded.
        now = time.monotonic()
        self._skegox_polled: dict[str, float] = {
            vac.serial_number: now for vac in self._skegox_vacs
        }

        super().__init__(
            hass,
            LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )

    @property
    def _ayla_vacs(self) -> list[SharkIqVacuum]:
        return [v for v in self.shark_vacs.values() if isinstance(v, SharkIqVacuum)]

    @property
    def _skegox_vacs(self) -> list[SkegoxVacuum]:
        return [v for v in self.shark_vacs.values() if isinstance(v, SkegoxVacuum)]

    @property
    def online_dsns(self) -> set[str]:
        """Get the set of all online DSNs."""
        return self._online_dsns

    def device_is_online(self, dsn: str) -> bool:
        """Return the online state of a given vacuum dsn."""
        return dsn in self._online_dsns

    @staticmethod
    async def _async_update_vacuum(sharkiq: SharkIqVacuum) -> None:
        """Asynchronously update the data for a single vacuum."""
        dsn = sharkiq.serial_number
        LOGGER.debug("Updating sharkiq data for device DSN %s", dsn)
        async with asyncio.timeout(API_TIMEOUT):
            await sharkiq.async_update()

    async def _async_fetch_ayla(self) -> set[str]:
        """Refresh the Ayla token if needed, then update every online Ayla vacuum."""
        if self.ayla_api.token_expiring_soon:
            await self.ayla_api.async_refresh_auth()

        ayla_vacs = {vac.serial_number: vac for vac in self._ayla_vacs}
        all_vacuums = await self.ayla_api.async_list_devices()
        online = {
            v["dsn"]
            for v in all_vacuums
            if v["connection_status"] == "Online" and v["dsn"] in ayla_vacs
        }

        LOGGER.debug("Updating sharkiq data")
        await asyncio.gather(*(self._async_update_vacuum(ayla_vacs[d]) for d in online))
        return online

    def _skegox_due(self, vac: SkegoxVacuum, now: float) -> bool:
        """Decide whether a vacuum on the newer service is polled on this tick.

        Polled on every tick while it is out working or was just given a command,
        and every SKEGOX_IDLE_INTERVAL while it sits on its dock, to go easy on
        Shark's service.
        """
        polled = self._skegox_polled.get(vac.serial_number)
        if polled is None:
            return True
        commanded = vac.last_command_at
        if commanded is not None and (
            commanded > polled
            or now - commanded < SKEGOX_ACTIVE_AFTER_COMMAND.total_seconds()
        ):
            return True
        busy = vac.is_online and vac.state not in (VacuumState.DOCKED, VacuumState.IDLE)
        interval = UPDATE_INTERVAL if busy else SKEGOX_IDLE_INTERVAL
        return now - polled >= interval.total_seconds() - POLL_SLACK

    async def _async_update_skegox_vacuum(self, vac: SkegoxVacuum, now: float) -> None:
        """Reload one vacuum from the newer service."""
        LOGGER.debug("Updating sharkiq data for device %s", vac.serial_number)
        async with asyncio.timeout(API_TIMEOUT):
            await vac.async_update()
        self._skegox_polled[vac.serial_number] = now

    async def _async_fetch_skegox(self) -> set[str]:
        """Update the vacuums on the newer service that are due."""
        if self.ayla_api.auth0_token_expiring_soon:
            raise SharkIqAuthExpiringError

        now = time.monotonic()
        skegox_vacs = self._skegox_vacs
        await asyncio.gather(
            *(
                self._async_update_skegox_vacuum(vac, now)
                for vac in skegox_vacs
                if self._skegox_due(vac, now)
            )
        )
        return {vac.serial_number for vac in skegox_vacs if vac.is_online}

    async def _async_fetch(self) -> None:
        """Update the vacuums on both services."""
        online: set[str] = set()
        if self._ayla_vacs:
            online |= await self._async_fetch_ayla()
        if self._skegox_vacs:
            online |= await self._async_fetch_skegox()
        self._online_dsns = online

    async def _async_sign_in_again(self, err: Exception) -> None:
        """Get new credentials with the Auth0 refresh token.

        Only a rejected refresh token asks the user to sign in again.  Anything
        else is retried, at most once per SIGN_IN_RETRY_INTERVAL so a lasting
        problem never turns into a stream of sign-in requests.
        """
        now = time.monotonic()
        if (
            self._last_sign_in_attempt is not None
            and now - self._last_sign_in_attempt
            < SIGN_IN_RETRY_INTERVAL.total_seconds()
        ):
            raise UpdateFailed(f"Shark IQ authentication failed: {err}") from err
        self._last_sign_in_attempt = now

        try:
            async with asyncio.timeout(API_TIMEOUT):
                await self.ayla_api.async_sign_in()
        except SharkIqReauthRequiredError as exc:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="browser_login_required",
            ) from exc
        except (SharkIqAuthError, TimeoutError, aiohttp.ClientError) as exc:
            raise UpdateFailed(f"Error signing in to the Shark IQ API: {exc}") from exc

    @override
    async def _async_update_data(self) -> bool:
        """Update data device by device."""
        try:
            try:
                await self._async_fetch()
            except AUTH_ERRORS as err:
                LOGGER.debug("Bad auth state.  Signing in again", exc_info=err)
                await self._async_sign_in_again(err)
                await self._async_fetch()
        except (ConfigEntryAuthFailed, UpdateFailed):
            raise
        except AUTH_ERRORS as err:
            raise UpdateFailed(f"Shark IQ authentication failed: {err}") from err
        except (SkegoxApiError, aiohttp.ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Error talking to Shark: {err}") from err
        except Exception as err:
            LOGGER.exception("Unexpected error updating SharkIQ")
            raise UpdateFailed(err) from err

        return True
