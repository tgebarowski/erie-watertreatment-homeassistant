"""History import into external statistics."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.erie_watertreatment import history as history_mod
from custom_components.erie_watertreatment.const import CONF_DEVICE_ID, CONF_DEVICE_NAME, DOMAIN
from custom_components.erie_watertreatment.history import (
    ErieHistory,
    backfill_water_rows,
    regeneration_rows,
)

UTC = timezone.utc
NOW = datetime(2026, 11, 28, 23, 40, tzinfo=UTC)
PER_HOUR = 10  # litres in every hour that has hourly data
LUMP = 582_302  # meter reading at first connection, Dec 2021


class FakeHistoryApi:
    """Monthly totals since Dec 2021, hourly data from Nov 2025, like the real API."""

    hourly_since = date(2025, 11, 1)

    def __init__(self):
        self.day_calls = 0
        self.events = [
            {"datetime": "2019-03-21T01:51:48+00:00", "salt_used": 1295, "percentage": 50},
            {"datetime": "2026-11-27T00:00:40+00:00", "salt_used": 1176, "percentage": 46},
            {"datetime": "2026-11-27T00:30:00+00:00", "salt_used": 1000, "percentage": 40},
            {"datetime": "2026-11-28T23:00:00+00:00", "salt_used": 900, "percentage": 40},
        ]

    def _days(self, year, month):
        first = date(year, month, 1)
        nxt = date(year + month // 12, month % 12 + 1, 1)
        return (nxt - first).days

    def month_total(self, year, month):
        if (year, month) == (2021, 12):
            return LUMP
        if (year, month) < (2022, 1):
            return 0
        if date(year, month, 1) >= self.hourly_since:
            return self._days(year, month) * 24 * PER_HOUR
        return 15_000

    def year(self, year):
        return [self.month_total(year, m) for m in range(1, 13)]

    def month(self, year, month):
        if date(year, month, 1) < self.hourly_since:
            # Older daily data is missing, except the lump month which
            # reports a meter reading on one day.
            return [1_286_809] + [0] * 30 if (year, month) == (2025, 10) else [0] * 31
        return [24 * PER_HOUR] * self._days(year, month)

    def day(self, day):
        self.day_calls += 1
        return [PER_HOUR] * 24 if day >= self.hourly_since else [0] * 24

    def regenerations(self):
        return list(self.events)


def test_backfill_uses_monthly_totals_then_hourly():
    rows = backfill_water_rows(FakeHistoryApi(), NOW)
    starts = [start for start, _ in rows]

    monthly = [r for r in rows if r[0] < datetime(2025, 11, 1, tzinfo=UTC)]
    assert monthly[0] == (datetime(2022, 1, 15, 12, tzinfo=UTC), 15_000)  # lump skipped
    assert monthly[-1] == (datetime(2025, 10, 15, 12, tzinfo=UTC), 15_000)
    assert len(monthly) == 46  # Jan 2022 .. Oct 2025
    assert LUMP not in [value for _, value in rows]

    hourly = rows[len(monthly):]
    assert hourly[0] == (datetime(2025, 11, 1, 0, tzinfo=UTC), PER_HOUR)
    # The last hour imported ended two hours before now (21:00 UTC).
    assert hourly[-1][0] == datetime(2026, 11, 28, 20, tzinfo=UTC)
    assert starts == sorted(starts) and len(set(starts)) == len(starts)


def test_regeneration_rows_group_by_hour_and_respect_window():
    events = FakeHistoryApi().events
    salt, count = regeneration_rows(events, None, datetime(2026, 11, 28, 21, tzinfo=UTC))
    assert salt == [
        (datetime(2019, 3, 21, 1, tzinfo=UTC), 1.295),
        (datetime(2026, 11, 27, 0, tzinfo=UTC), 2.176),
    ]
    assert count == [(datetime(2019, 3, 21, 1, tzinfo=UTC), 1), (datetime(2026, 11, 27, 0, tzinfo=UTC), 2)]

    salt, _ = regeneration_rows(events, datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 29, tzinfo=UTC))
    assert salt == [(datetime(2026, 11, 27, 0, tzinfo=UTC), 2.176), (datetime(2026, 11, 28, 23, tzinfo=UTC), 0.9)]


async def _changes(hass, sid, period, start):
    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, {sid}, period, None, {"change", "sum"}
    )
    return stats.get(sid, [])


@pytest.fixture
async def history(hass):
    # Month boundaries follow the HA time zone; the fake data is in UTC.
    await hass.config.async_set_time_zone("UTC")
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_DEVICE_ID: 735, CONF_DEVICE_NAME: "IQSoft26"})
    history = ErieHistory(hass, SimpleNamespace(device=SimpleNamespace(id=735)), entry)
    history._api = FakeHistoryApi()
    return history


async def test_first_run_imports_everything_and_later_runs_add_new_hours(hass, history, freezer):
    freezer.move_to(NOW)
    with patch.object(history_mod, "API_PAUSE", 0):
        await history.async_run()
    await async_wait_recording_done(hass)

    water = history.water["statistic_id"]
    assert water == "erie_watertreatment:water_735"
    months = await _changes(hass, water, "month", datetime(2021, 1, 1, tzinfo=UTC))
    by_month = {datetime.fromtimestamp(m["start"], UTC).strftime("%Y-%m"): m["change"] for m in months}
    assert by_month["2022-01"] == 15_000
    assert by_month["2025-10"] == 15_000
    assert by_month["2026-10"] == 31 * 24 * PER_HOUR
    assert "2021-12" not in by_month
    total_before = months[-1]["sum"]

    salt = await _changes(hass, history.salt["statistic_id"], "month", datetime(2019, 1, 1, tzinfo=UTC))
    assert round(salt[-1]["sum"], 3) == 3.471  # 1.295 + 2.176; 23:00 today is too recent
    regens = await _changes(hass, history.regenerations["statistic_id"], "month", datetime(2019, 1, 1, tzinfo=UTC))
    assert regens[-1]["sum"] == 3

    # Three hours later: three more hours of water and the 23:00 regeneration.
    history._api.day_calls = 0
    freezer.move_to(NOW + timedelta(hours=3))
    await history.async_run()
    await async_wait_recording_done(hass)

    months = await _changes(hass, water, "month", datetime(2021, 1, 1, tzinfo=UTC))
    assert months[-1]["sum"] == total_before + 3 * PER_HOUR
    assert history._api.day_calls <= 2
    salt = await _changes(hass, history.salt["statistic_id"], "month", datetime(2019, 1, 1, tzinfo=UTC))
    assert round(salt[-1]["sum"], 3) == 4.371
