"""The recorder must keep long-term statistics for the water meter."""

from homeassistant.components.recorder.statistics import async_list_statistic_ids
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)


async def test_recorder_lists_statistics(hass, mock_api, config_entry):
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    ids = {s["statistic_id"]: s for s in await async_list_statistic_ids(hass)}
    volume = ids["sensor.erie_watertreatment_total_volume"]
    assert volume["has_sum"] is True
    assert volume["statistics_unit_of_measurement"] == "L"
    assert "sensor.erie_watertreatment_nr_regenerations" in ids
    assert "sensor.erie_watertreatment_flow" not in ids
