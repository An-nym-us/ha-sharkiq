"""Shark IQ sensors: battery and Wi-Fi signal."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SharkIqConfigEntry, SharkVacuum
from .entity import SharkEntity
from .sharkiq_lib import Properties


def _battery(sharkiq: SharkVacuum) -> int | None:
    value = sharkiq.get_property_value(Properties.BATTERY_CAPACITY)
    return value if isinstance(value, int) else None


def _wifi_signal(sharkiq: SharkVacuum) -> int | None:
    value = sharkiq.get_property_value(Properties.RSSI)
    # Some models report the strength without its minus sign.
    return -abs(value) if isinstance(value, int) else None


@dataclass(frozen=True, kw_only=True)
class SharkSensorDescription(SensorEntityDescription):
    """Describes a Shark sensor."""

    value_fn: Callable[[SharkVacuum], int | None]


SENSORS = (
    SharkSensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_battery,
    ),
    SharkSensorDescription(
        key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_wifi_signal,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: SharkIqConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of every Shark vacuum."""
    coordinator = config_entry.runtime_data
    async_add_entities(
        SharkSensor(sharkiq, coordinator, description)
        for sharkiq in coordinator.shark_vacs.values()
        for description in SENSORS
    )


class SharkSensor(SharkEntity, SensorEntity):
    """A numeric reading of a Shark vacuum."""

    entity_description: SharkSensorDescription

    @property
    @override
    def native_value(self) -> int | None:
        """Return the reading."""
        return self.entity_description.value_fn(self.sharkiq)
