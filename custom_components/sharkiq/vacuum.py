"""Shark IQ Wrapper."""

from collections.abc import Iterable
from typing import Any, override


from homeassistant.components.vacuum import (
    Segment,
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_ROOMS, CLEAN_TYPE_DRY, DOMAIN, LOGGER
from .coordinator import SharkIqConfigEntry, SharkIqUpdateCoordinator, SharkVacuum
from .entity import shark_device_info
from .sharkiq_lib import (
    OperatingModes,
    PowerModes,
    Properties,
    SkegoxVacuum,
    VacuumState,
)

OPERATING_STATE_MAP = {
    OperatingModes.PAUSE: VacuumActivity.PAUSED,
    OperatingModes.START: VacuumActivity.CLEANING,
    OperatingModes.STOP: VacuumActivity.IDLE,
    OperatingModes.RETURN: VacuumActivity.RETURNING,
}

# Vacuums on Shark's newer service work out their own state.
SKEGOX_STATE_MAP = {
    VacuumState.DOCKED: VacuumActivity.DOCKED,
    VacuumState.CLEANING: VacuumActivity.CLEANING,
    VacuumState.PAUSED: VacuumActivity.PAUSED,
    VacuumState.RETURNING: VacuumActivity.RETURNING,
    VacuumState.IDLE: VacuumActivity.IDLE,
}

FAN_SPEEDS_MAP = {
    "Eco": PowerModes.ECO,
    "Normal": PowerModes.NORMAL,
    "Max": PowerModes.MAX,
}

STATE_RECHARGING_TO_RESUME = "recharging_to_resume"

# Attributes to expose
ATTR_ERROR_CODE = "last_error_code"
ATTR_ERROR_MSG = "last_error_message"
ATTR_LOW_LIGHT = "low_light"
ATTR_RECHARGE_RESUME = "recharge_and_resume"


def _room_key(room: str) -> str:
    """Return a room name reduced to what identifies it."""
    return " ".join(room.replace("_", " ").split()).casefold()


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: SharkIqConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Shark IQ vacuum cleaner."""
    coordinator = config_entry.runtime_data
    devices: Iterable[SharkVacuum] = coordinator.shark_vacs.values()
    device_names = [d.name for d in devices]
    LOGGER.debug(
        "Found %d Shark IQ device(s): %s",
        len(device_names),
        ", ".join([d.name for d in devices]),
    )
    async_add_entities([SharkVacuumEntity(d, coordinator) for d in devices])


class SharkVacuumEntity(CoordinatorEntity[SharkIqUpdateCoordinator], StateVacuumEntity):
    """Shark IQ vacuum entity."""

    _attr_fan_speed_list = list(FAN_SPEEDS_MAP)
    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = (
        VacuumEntityFeature.FAN_SPEED
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.RETURN_HOME
        | VacuumEntityFeature.START
        | VacuumEntityFeature.STATE
        | VacuumEntityFeature.STOP
        | VacuumEntityFeature.LOCATE
        | VacuumEntityFeature.CLEAN_AREA
    )
    # The rooms last compared with the area mapping, so a change is reported once.
    _checked_segments: frozenset[tuple[str, str]] | None = None
    _unrecorded_attributes = frozenset({ATTR_ROOMS})

    def __init__(
        self, sharkiq: SharkVacuum, coordinator: SharkIqUpdateCoordinator
    ) -> None:
        """Create a new SharkVacuumEntity."""
        super().__init__(coordinator)
        self.sharkiq = sharkiq
        self._attr_unique_id = sharkiq.serial_number
        self._attr_device_info = shark_device_info(sharkiq)

    @override
    def clean_spot(self, **kwargs: Any) -> None:
        """Clean a spot. Not yet implemented."""
        raise NotImplementedError

    @override
    def send_command(
        self,
        command: str,
        params: dict[str, Any] | list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Send a command to the vacuum. Not yet implemented."""
        raise NotImplementedError

    @property
    def is_online(self) -> bool:
        """Tell us if the device is online."""
        return self.coordinator.device_is_online(self.sharkiq.serial_number)

    @property
    def model(self) -> str:
        """Vacuum model number."""
        if self.sharkiq.vac_model_number:
            return self.sharkiq.vac_model_number
        return self.sharkiq.oem_model_number

    @property
    def error_code(self) -> int | None:
        """Return the last observed error code (or None)."""
        return self.sharkiq.error_code

    @property
    def error_message(self) -> str | None:
        """Return the last observed error message (or None)."""
        if not self.error_code:
            return None
        return self.sharkiq.error_text

    @property
    def recharging_to_resume(self) -> int | None:
        """Return True if vacuum set to recharge and resume cleaning."""
        return self.sharkiq.get_property_value(Properties.RECHARGING_TO_RESUME)

    @property
    @override
    def activity(self) -> VacuumActivity | None:
        """Get the current vacuum state.

        NB: Currently, we do not return an error state
        because they can be very, very stale. In the app,
        these are (usually) handled by showing the robot as
        stopped and sending the user a notification.
        """
        if isinstance(self.sharkiq, SkegoxVacuum):
            return SKEGOX_STATE_MAP.get(self.sharkiq.state)
        if self.sharkiq.get_property_value(Properties.CHARGING_STATUS):
            return VacuumActivity.DOCKED
        op_mode = self.sharkiq.get_property_value(Properties.OPERATING_MODE)
        return OPERATING_STATE_MAP.get(op_mode)

    @property
    @override
    def available(self) -> bool:
        """Determine if the sensor is available based on API results."""
        # If the last update was successful...
        return self.coordinator.last_update_success and self.is_online

    @override
    async def async_return_to_base(self, **kwargs: Any) -> None:
        """Have the device return to base."""
        await self.sharkiq.async_set_operating_mode(OperatingModes.RETURN)
        await self.coordinator.async_refresh()

    @override
    async def async_pause(self) -> None:
        """Pause the cleaning task."""
        await self.sharkiq.async_set_operating_mode(OperatingModes.PAUSE)
        await self.coordinator.async_refresh()

    @override
    async def async_start(self) -> None:
        """Start the device."""
        await self.sharkiq.async_set_operating_mode(OperatingModes.START)
        await self.coordinator.async_refresh()

    @override
    async def async_stop(self, **kwargs: Any) -> None:
        """Stop the device."""
        await self.sharkiq.async_set_operating_mode(OperatingModes.STOP)
        await self.coordinator.async_refresh()

    @override
    async def async_locate(self, **kwargs: Any) -> None:
        """Cause the device to generate a loud chirp."""
        await self.sharkiq.async_find_device()

    @property
    def rooms(self) -> dict[str, str]:
        """The rooms that can be cleaned: a fixed id for each, mapped to its name.

        Vacuums on Shark's newer service keep the robot's own room id when a
        room is renamed in the app.  On the older service the name is the id.
        """
        if isinstance(self.sharkiq, SkegoxVacuum):
            return self.sharkiq.rooms
        return {room: room for room in self.available_rooms or []}

    @override
    async def async_get_segments(self) -> list[Segment]:
        """Get the rooms, for mapping them to Home Assistant areas."""
        return [Segment(id=room_id, name=name) for room_id, name in self.rooms.items()]

    @override
    async def async_clean_segments(self, segment_ids: list[str], **kwargs: Any) -> None:
        """Vacuum the rooms behind Home Assistant's clean-area action."""
        rooms = self.rooms
        # A room that no longer exists is skipped; the mapping gets flagged below.
        room_ids = [room_id for room_id in segment_ids if room_id in rooms]
        if not room_ids:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_room",
                translation_placeholders={"room": ", ".join(segment_ids)},
            )
        LOGGER.debug("Cleaning segment(s): %s", room_ids)
        await self.sharkiq.async_clean_rooms(room_ids)
        await self.coordinator.async_refresh()

    @callback
    def _async_check_segments_changed(self) -> None:
        """Ask the user to map rooms to areas again when the robot's rooms changed."""
        if self.registry_entry is None or (last_seen := self.last_seen_segments) is None:
            return
        current = frozenset(self.rooms.items())
        if not current or current == self._checked_segments:
            return
        self._checked_segments = current
        if current != {(segment.id, segment.name) for segment in last_seen}:
            self.async_create_segments_issue()

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        self._async_check_segments_changed()
        super()._handle_coordinator_update()

    async def async_clean_room(
        self,
        rooms: list[str],
        clean_type: str = CLEAN_TYPE_DRY,
        passes: int = 1,
        **kwargs: Any,
    ) -> None:
        """Clean specific rooms: vacuum or mop them, in one or more passes."""
        rooms_to_clean = []
        # Match the way a room is written in automations to the robot's own
        # spelling: "living_room" and "Living room" both mean "Living Room".
        valid_rooms = {
            _room_key(valid_room): valid_room
            for valid_room in self.available_rooms or []
        }
        for room in rooms:
            if (valid_room := valid_rooms.get(_room_key(room))) is not None:
                rooms_to_clean.append(valid_room)
            else:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="invalid_room",
                    translation_placeholders={"room": room},
                )

        LOGGER.debug("Cleaning room(s): %s (%s, %d passes)", rooms_to_clean, clean_type, passes)
        if isinstance(self.sharkiq, SkegoxVacuum):
            try:
                await self.sharkiq.async_clean_rooms(
                    rooms_to_clean, clean_type=clean_type, clean_count=passes
                )
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
        elif clean_type != CLEAN_TYPE_DRY or passes != 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="room_options_not_supported",
            )
        else:
            await self.sharkiq.async_clean_rooms(rooms_to_clean)
        await self.coordinator.async_refresh()

    @property
    @override
    def fan_speed(self) -> str | None:
        """Return the current fan speed."""
        fan_speed = None
        speed_level = self.sharkiq.get_property_value(Properties.POWER_MODE)
        for k, val in FAN_SPEEDS_MAP.items():
            if val == speed_level:
                fan_speed = k
        return fan_speed

    @override
    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        """Set the fan speed."""
        await self.sharkiq.async_set_property_value(
            Properties.POWER_MODE, FAN_SPEEDS_MAP.get(fan_speed.capitalize())
        )
        await self.coordinator.async_refresh()

    # Various attributes we want to expose
    @property
    def recharge_resume(self) -> bool | None:
        """Recharge and resume mode active."""
        return self.sharkiq.get_property_value(Properties.RECHARGE_RESUME)

    @property
    def rssi(self) -> int | None:
        """Get the WiFi RSSI."""
        return self.sharkiq.get_property_value(Properties.RSSI)

    @property
    def low_light(self):
        """Let us know if the robot is operating in low-light mode."""
        return self.sharkiq.get_property_value(Properties.LOW_LIGHT_MISSION)

    @property
    def available_rooms(self) -> list | None:
        """Return a list of rooms available to clean."""
        if isinstance(self.sharkiq, SkegoxVacuum):
            return self.sharkiq.get_room_list()
        room_list = self.sharkiq.get_property_value(Properties.ROBOT_ROOM_LIST)
        if room_list:
            return room_list.split(":")[1:]
        return []

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return a dictionary of device state attributes specific to sharkiq."""
        return {
            ATTR_ERROR_CODE: self.error_code,
            ATTR_ERROR_MSG: self.sharkiq.error_text,
            ATTR_LOW_LIGHT: self.low_light,
            ATTR_RECHARGE_RESUME: self.recharge_resume,
            ATTR_ROOMS: self.available_rooms,
        }
