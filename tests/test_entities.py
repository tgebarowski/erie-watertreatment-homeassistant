"""Entity tests for the Erie Water Treatment integration."""

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.erie_watertreatment.const import DOMAIN

from .conftest import DEVICE_ID


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _refresh(hass: HomeAssistant) -> None:
    await hass.data[DOMAIN].async_refresh()
    await hass.async_block_till_done()


async def test_total_volume_records_long_term_statistics(hass, mock_api, config_entry):
    await _setup(hass, config_entry)

    state = hass.states.get("sensor.erie_watertreatment_total_volume")
    assert state.state == "1497744"
    assert state.attributes["state_class"] == "total_increasing"
    assert state.attributes["device_class"] == "water"
    assert state.attributes["unit_of_measurement"] == "L"


async def test_entity_ids_unchanged_and_grouped_under_device(hass, mock_api, config_entry):
    await _setup(hass, config_entry)

    registry = er.async_get(hass)
    expected = {
        "sensor.erie_watertreatment_total_volume",
        "sensor.erie_watertreatment_flow",
        "sensor.erie_watertreatment_nr_regenerations",
        "sensor.erie_watertreatment_last_regeneration",
        "sensor.erie_watertreatment_last_maintenance",
        "sensor.erie_watertreatment_warnings",
        "binary_sensor.erie_watertreatment_low_salt",
        "sensor.erie_watertreatment_flow_rate",
        "sensor.erie_watertreatment_remaining_capacity",
        "sensor.erie_watertreatment_days_until_regeneration",
        "sensor.erie_watertreatment_water_hardness",
        "binary_sensor.erie_watertreatment_holiday_mode",
    }
    entries = er.async_entries_for_config_entry(registry, config_entry.entry_id)
    assert {e.entity_id for e in entries} == expected
    assert all(e.unique_id.startswith(f"{DEVICE_ID}_") for e in entries)

    device_ids = {e.device_id for e in entries}
    assert len(device_ids) == 1
    device = dr.async_get(hass).async_get(device_ids.pop())
    assert device.name == "IQSoft 26"
    assert (DOMAIN, str(DEVICE_ID)) in device.identifiers


async def test_regenerations_and_timestamps(hass, mock_api, config_entry):
    await _setup(hass, config_entry)

    regens = hass.states.get("sensor.erie_watertreatment_nr_regenerations")
    assert regens.state == "1327"
    assert regens.attributes["state_class"] == "total_increasing"

    last_regen = hass.states.get("sensor.erie_watertreatment_last_regeneration")
    assert last_regen.state == "2026-11-28T00:00:45+00:00"
    assert last_regen.attributes["device_class"] == "timestamp"


async def test_flow_is_litres_since_previous_poll(hass, mock_api, api_state, config_entry):
    await _setup(hass, config_entry)
    flow = "sensor.erie_watertreatment_flow"
    assert hass.states.get(flow).state == "0"
    assert "state_class" not in hass.states.get(flow).attributes

    api_state["info"]["total_volume"] = "1497780 L"
    await _refresh(hass)
    assert hass.states.get(flow).state == "36"

    await _refresh(hass)
    assert hass.states.get(flow).state == "0"


async def test_low_salt_checks_every_warning(hass, mock_api, api_state, config_entry):
    await _setup(hass, config_entry)
    low_salt = "binary_sensor.erie_watertreatment_low_salt"
    assert hass.states.get(low_salt).state == STATE_OFF

    api_state["warnings"] = [
        {"description": "Service due."},
        {"description": "Salt level low.  Please check salt level."},
    ]
    await _refresh(hass)
    assert hass.states.get(low_salt).state == STATE_ON
    warnings = hass.states.get("sensor.erie_watertreatment_warnings").state
    assert warnings == "⚠️ Service due.\n⚠️ Salt level low.  Please check salt level."


async def test_unload(hass, mock_api, config_entry):
    await _setup(hass, config_entry)
    assert await hass.config_entries.async_unload(config_entry.entry_id)



async def test_live_sensors(hass, mock_api, api_state, config_entry):
    await _setup(hass, config_entry)

    flow = hass.states.get("sensor.erie_watertreatment_flow_rate")
    assert flow.state == "0.0"
    assert flow.attributes["unit_of_measurement"] == "L/min"
    assert flow.attributes["state_class"] == "measurement"

    capacity = hass.states.get("sensor.erie_watertreatment_remaining_capacity")
    assert capacity.state == "420"
    assert capacity.attributes["device_class"] == "volume_storage"
    capacity_entry = er.async_get(hass).async_get("sensor.erie_watertreatment_remaining_capacity")
    assert capacity_entry.options["sensor"]["suggested_display_precision"] == 0

    days = hass.states.get("sensor.erie_watertreatment_days_until_regeneration")
    assert days.state == "6"

    hardness = hass.states.get("sensor.erie_watertreatment_water_hardness")
    assert hardness.state == "21"
    assert hardness.attributes["unit_of_measurement"] == "°dH"

    holiday = "binary_sensor.erie_watertreatment_holiday_mode"
    assert hass.states.get(holiday).state == STATE_OFF

    api_state["flow"] = 7.5
    api_state["holiday_mode"] = True
    await _refresh(hass)
    assert hass.states.get("sensor.erie_watertreatment_flow_rate").state == "7.5"
    assert hass.states.get(holiday).state == STATE_ON


async def test_device_has_serial_and_firmware(hass, mock_api, config_entry):
    await _setup(hass, config_entry)
    entry = er.async_get(hass).async_get("sensor.erie_watertreatment_total_volume")
    device = dr.async_get(hass).async_get(entry.device_id)
    assert device.serial_number == "S02251104"
    assert device.sw_version == "74360 A02 D02"


async def test_failing_optional_endpoint_keeps_core_sensors(hass, mock_api, config_entry):
    mock_api.flow.side_effect = RuntimeError("boom")
    await _setup(hass, config_entry)
    assert hass.states.get("sensor.erie_watertreatment_total_volume").state == "1497744"
    assert hass.states.get("sensor.erie_watertreatment_flow_rate").state == "unknown"
