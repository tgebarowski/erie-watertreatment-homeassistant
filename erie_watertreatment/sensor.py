"""Sensors for Erie Water Treatment."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime, UnitOfVolume, UnitOfVolumeFlowRate
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import get_coordinator
from .entity import ErieEntity


def _to_int(value: Any) -> int | None:
    """Parse values such as 1497744 or '1497744 L'."""
    if value is None:
        return None
    try:
        return int(str(value).split()[0])
    except (ValueError, IndexError):
        return None


def _to_number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _to_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    return dt_util.parse_datetime(str(value))


def _warnings_text(value: Any) -> str | None:
    lines = [f"⚠️ {w['description']}" for w in value or [] if w.get("description")]
    return "\n".join(lines) if lines else None


@dataclass(frozen=True, kw_only=True)
class ErieSensorDescription(SensorEntityDescription):
    """Describes an Erie sensor read straight from coordinator data."""

    value_fn: Callable[[Any], Any]


SENSORS: tuple[ErieSensorDescription, ...] = (
    ErieSensorDescription(
        key="total_volume",
        name="Total volume",
        icon="mdi:water",
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value_fn=_to_int,
    ),
    ErieSensorDescription(
        key="nr_regenerations",
        name="Regenerations",
        icon="mdi:recycle",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_to_int,
    ),
    ErieSensorDescription(
        key="last_regeneration",
        name="Last regeneration",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_to_datetime,
    ),
    ErieSensorDescription(
        key="last_maintenance",
        name="Last maintenance",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_to_datetime,
    ),
    ErieSensorDescription(
        key="flow_rate",
        name="Flow rate",
        icon="mdi:water-pump",
        device_class=SensorDeviceClass.VOLUME_FLOW_RATE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolumeFlowRate.LITERS_PER_MINUTE,
        value_fn=_to_number,
    ),
    ErieSensorDescription(
        key="remaining_capacity",
        name="Capacity until regeneration",
        icon="mdi:gauge",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=0,
        value_fn=_to_int,
    ),
    ErieSensorDescription(
        key="days_until_regeneration",
        name="Days until regeneration",
        icon="mdi:calendar-refresh",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=_to_int,
    ),
    ErieSensorDescription(
        key="warnings",
        name="Warnings",
        icon="mdi:alert-outline",
        value_fn=_warnings_text,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = await get_coordinator(hass)
    entities: list[SensorEntity] = [
        ErieSensor(coordinator, entry, description) for description in SENSORS
    ]
    entities.append(ErieFlowSensor(coordinator, entry))
    entities.append(ErieHardnessSensor(coordinator, entry))
    async_add_entities(entities)


class ErieSensor(ErieEntity, SensorEntity):
    """A sensor whose value comes straight from the Erie API."""

    entity_description: ErieSensorDescription

    def __init__(self, coordinator, entry, description: ErieSensorDescription) -> None:
        super().__init__(coordinator, entry, description.key, "sensor")
        self.entity_description = description

    @property
    def native_value(self):
        data = self.coordinator.data
        if not data:
            return None
        return self.entity_description.value_fn(data.get(self.entity_description.key))


class ErieFlowSensor(ErieEntity, SensorEntity):
    """Litres used since the previous poll.

    Kept for existing dashboards. It is a per-poll difference, not a meter,
    so it has no state class: use the total volume sensor for statistics.
    """

    _attr_name = "Usage since last poll"
    _attr_icon = "mdi:water-outline"
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "flow", "sensor")
        self._last_total = self._current_total()
        self._attr_native_value = 0

    def _current_total(self) -> int | None:
        data = self.coordinator.data
        return _to_int(data.get("total_volume")) if data else None

    @callback
    def _handle_coordinator_update(self) -> None:
        total = self._current_total()
        if total is not None and self._last_total is not None and total >= self._last_total:
            self._attr_native_value = total - self._last_total
        else:
            self._attr_native_value = 0
        if total is not None:
            self._last_total = total
        super()._handle_coordinator_update()


class ErieHardnessSensor(ErieEntity, SensorEntity):
    """Incoming water hardness as configured on the softener."""

    _attr_name = "Water hardness"
    _attr_icon = "mdi:water-opacity"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "water_hardness", "sensor")

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        return _to_int(data.get("hardness"))

    @property
    def native_unit_of_measurement(self):
        return (self.coordinator.data or {}).get("hardness_unit")
