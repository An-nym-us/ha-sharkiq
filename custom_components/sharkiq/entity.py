"""Base class for the entities that sit next to a Shark vacuum entity."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SHARK
from .coordinator import SharkIqUpdateCoordinator, SharkVacuum
from .sharkiq_lib import Properties


def shark_device_info(sharkiq: SharkVacuum) -> DeviceInfo:
    """Describe a vacuum's device.

    Every entity of a vacuum passes the full description, because whichever
    platform loads first is the one that creates the device.
    """
    return DeviceInfo(
        identifiers={(DOMAIN, sharkiq.serial_number)},
        manufacturer=SHARK,
        model=sharkiq.vac_model_number or sharkiq.oem_model_number,
        name=sharkiq.name,
        sw_version=sharkiq.get_property_value(Properties.ROBOT_FIRMWARE_VERSION),
    )


class SharkEntity(CoordinatorEntity[SharkIqUpdateCoordinator]):
    """A reading of one Shark vacuum, attached to the vacuum's device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        sharkiq: SharkVacuum,
        coordinator: SharkIqUpdateCoordinator,
        description: EntityDescription,
    ) -> None:
        """Create the entity."""
        super().__init__(coordinator)
        self.sharkiq = sharkiq
        self.entity_description = description
        self._attr_unique_id = f"{sharkiq.serial_number}_{description.key}"
        self._attr_device_info = shark_device_info(sharkiq)

    @property
    def available(self) -> bool:
        """Readings are only current while the vacuum is online."""
        return (
            self.coordinator.last_update_success
            and self.coordinator.device_is_online(self.sharkiq.serial_number)
        )
