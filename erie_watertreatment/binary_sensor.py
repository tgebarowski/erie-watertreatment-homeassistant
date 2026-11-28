"""Binary sensors for Erie Water Treatment."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import get_coordinator
from .entity import ErieEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = await get_coordinator(hass)
    async_add_entities([ErieLowSaltBinarySensor(coordinator, entry), ErieHolidayModeBinarySensor(coordinator, entry)])


class ErieLowSaltBinarySensor(ErieEntity, BinarySensorEntity):
    """On when any active warning mentions salt."""

    _attr_name = "Low salt"
    _attr_icon = "mdi:shaker-outline"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "low_salt", "binary_sensor")

    @property
    def is_on(self) -> bool:
        data = self.coordinator.data
        if not data:
            return False
        return any(
            "salt" in str(warning.get("description", "")).lower()
            for warning in data.get("warnings") or []
        )


class ErieHolidayModeBinarySensor(ErieEntity, BinarySensorEntity):
    """On while the softener is in holiday mode."""

    _attr_name = "Holiday mode"
    _attr_icon = "mdi:palm-tree"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "holiday_mode", "binary_sensor")

    @property
    def is_on(self) -> bool | None:
        value = (self.coordinator.data or {}).get("holiday_mode")
        return None if value is None else bool(value)
