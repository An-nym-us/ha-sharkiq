"""Shark IQ binary sensors: the mop plate and the water tanks.

Only vacuums on Shark's newer service report these, and only models that have the
part.  An entity is created for each one a vacuum actually reports.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SharkIqConfigEntry
from .entity import SharkEntity
from .sharkiq_lib import SkegoxVacuum


@dataclass(frozen=True, kw_only=True)
class SharkBinarySensorDescription(BinarySensorEntityDescription):
    """Describes a Shark binary sensor."""

    value_fn: Callable[[SkegoxVacuum], bool | None]


BINARY_SENSORS = (
    # With the mop plate on, a plain start mops instead of vacuuming.
    SharkBinarySensorDescription(
        key="mop_plate_attached",
        translation_key="mop_plate_attached",
        value_fn=lambda sharkiq: sharkiq.mop_plate_attached,
    ),
    SharkBinarySensorDescription(
        key="water_tank_empty",
        translation_key="water_tank_empty",
        value_fn=lambda sharkiq: sharkiq.water_tank_empty,
    ),
    SharkBinarySensorDescription(
        key="dock_clean_tank_empty",
        translation_key="dock_clean_tank_empty",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda sharkiq: sharkiq.dock_clean_tank_empty,
    ),
    SharkBinarySensorDescription(
        key="dock_dirty_tank_full",
        translation_key="dock_dirty_tank_full",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda sharkiq: sharkiq.dock_dirty_tank_full,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: SharkIqConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors that each vacuum reports."""
    coordinator = config_entry.runtime_data
    async_add_entities(
        SharkBinarySensor(sharkiq, coordinator, description)
        for sharkiq in coordinator.shark_vacs.values()
        if isinstance(sharkiq, SkegoxVacuum)
        for description in BINARY_SENSORS
        if description.value_fn(sharkiq) is not None
    )


class SharkBinarySensor(SharkEntity, BinarySensorEntity):
    """A yes/no reading of a Shark vacuum."""

    entity_description: SharkBinarySensorDescription

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the reading."""
        return self.entity_description.value_fn(self.sharkiq)
