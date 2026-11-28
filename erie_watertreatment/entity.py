"""Shared base entity for Erie Water Treatment."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import CONF_DEVICE_ID, CONF_DEVICE_NAME, DOMAIN

MANUFACTURER = "Erie / Pentair"
MODEL = "IQSoft"


class ErieEntity(CoordinatorEntity[DataUpdateCoordinator]):
    """Base entity bound to one Erie water softener device."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DataUpdateCoordinator,
        entry: ConfigEntry,
        key: str,
        platform: str,
    ) -> None:
        super().__init__(coordinator)
        device_id = str(entry.data[CONF_DEVICE_ID])
        self._key = key
        self._attr_unique_id = f"{device_id}_{key}"
        # Keep the entity IDs from earlier versions so dashboards and
        # automations keep working after the entities gain a unique ID.
        self.entity_id = f"{platform}.{DOMAIN}_{key}"
        data = coordinator.data or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=entry.data.get(CONF_DEVICE_NAME) or "Erie water softener",
            manufacturer=MANUFACTURER,
            model=MODEL,
            serial_number=data.get("serial"),
            sw_version=data.get("software"),
        )
