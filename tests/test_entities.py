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

