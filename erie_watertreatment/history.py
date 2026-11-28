"""Import Erie Connect history into Home Assistant long-term statistics.

Erie Connect keeps more history than Home Assistant has recorded:

- monthly water totals for several years (``graphs/year``)
- daily and hourly water use for roughly the last year (``graphs/month``,
  ``graphs/day``), bucketed in UTC
- every regeneration with the salt it used (``regenerations``)

This module imports them as external statistics owned by the integration,
so month and year views are filled from the start. The first run imports
everything; later runs add the hours completed since the last run.
"""

from __future__ import annotations

import asyncio
import logging
import time as time_mod
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfMass, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import MassConverter, VolumeConverter

from .api import get_json
from .const import CONF_DEVICE_ID, CONF_DEVICE_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

UTC = timezone.utc
HOUR = timedelta(hours=1)
HISTORY_INTERVAL = timedelta(hours=1)
# Import an hour only once it ended this long ago, so the cloud has its data.
SAFETY_LAG = timedelta(hours=2)
# How many years of monthly totals to look for.
HISTORY_YEARS = 10
# A month this many times the median is the meter reading at first
# connection, not real usage.
LUMP_FACTOR = 5
# Daily data counts as complete when it adds up to the monthly total.
DAILY_TOLERANCE = 0.05
# Pause between calls during the first import, to be gentle on the API.
API_PAUSE = 0.3


class ErieHistoryApi:
    """Read-only access to the history endpoints."""

    def __init__(self, api) -> None:
        self._api = api
        self._base = f"/water_softeners/{api.device.id}"

    def _graph(self, period: str, **params: int) -> list[int]:
        query = "&".join(f"{key}={value}" for key, value in params.items())
        content = get_json(self._api, f"{self._base}/graphs/{period}?{query}")
        return [int(point.get("y") or 0) for point in content.get("graph", [])]

    def year(self, year: int) -> list[int]:
        return self._graph("year", year=year)

    def month(self, year: int, month: int) -> list[int]:
        return self._graph("month", year=year, month=month)

    def day(self, day: date) -> list[int]:
        return self._graph("day", year=day.year, month=day.month, day=day.day)

    def regenerations(self) -> list[dict]:
        return get_json(self._api, f"{self._base}/regenerations") or []


def cutoff(now: datetime) -> datetime:
    """Latest end of an hour that is safe to import."""
    return (now - SAFETY_LAG).replace(minute=0, second=0, microsecond=0)


def _month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=UTC)


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def hourly_rows(
    api: ErieHistoryApi, start: datetime, end: datetime, pause: float = 0
) -> list[tuple[datetime, float]]:
    """Hourly water use for every hour in [start, end)."""
    rows: list[tuple[datetime, float]] = []
    day = start.date()
    while datetime.combine(day, time(), UTC) < end:
        for hour, value in enumerate(api.day(day)[:24]):
            hour_start = datetime.combine(day, time(hour), UTC)
            if hour_start >= start and hour_start + HOUR <= end:
                rows.append((hour_start, value))
        day += timedelta(days=1)
        if pause:
            time_mod.sleep(pause)
    return rows


def backfill_water_rows(
    api: ErieHistoryApi, now: datetime, pause: float = 0
) -> list[tuple[datetime, float]]:
    """All water history: monthly totals, then hourly where it exists."""
    totals: list[tuple[int, int, int]] = []
    for year in range(now.year - HISTORY_YEARS + 1, now.year + 1):
        for month, value in enumerate(api.year(year)[:12], start=1):
            if (year, month) < (now.year, now.month):
                totals.append((year, month, value))
    while totals and totals[0][2] == 0:
        totals.pop(0)

    # Walk back from last month while the daily data adds up to the monthly
    # total; hourly import starts at the oldest such month.
    hourly_from = _month_start(now.year, now.month)
    for year, month, value in reversed(totals):
        daily = sum(api.month(year, month))
        if abs(daily - value) > DAILY_TOLERANCE * max(value, 1):
            break
        hourly_from = _month_start(year, month)
        if pause:
            time_mod.sleep(pause)

    nonzero = sorted(value for *_, value in totals if value)
    median = nonzero[len(nonzero) // 2] if nonzero else 0
    rows: list[tuple[datetime, float]] = []
    for year, month, value in totals:
        if _month_start(year, month) >= hourly_from:
            break
        if median and value > LUMP_FACTOR * median:
            _LOGGER.debug("%s: skipping %04d-%02d (%s L), the initial meter reading", DOMAIN, year, month, value)
            continue
        # One row per month, mid-month so it lands in that month in any time zone.
        rows.append((datetime(year, month, 15, 12, tzinfo=UTC), value))

    rows.extend(hourly_rows(api, hourly_from, cutoff(now), pause))
    return rows


def regeneration_rows(
    events: Iterable[dict], start: datetime | None, end: datetime
) -> tuple[list[tuple[datetime, float]], list[tuple[datetime, float]]]:
    """Salt (kg) and regeneration count per hour in [start, end)."""
    salt: dict[datetime, float] = defaultdict(float)
    count: dict[datetime, float] = defaultdict(float)
    for event in events:
        when = dt_util.parse_datetime(str(event.get("datetime", "")))
        if when is None:
            continue
        hour = dt_util.as_utc(when).replace(minute=0, second=0, microsecond=0)
        if (start is not None and hour < start) or hour + HOUR > end:
            continue
        salt[hour] += (event.get("salt_used") or 0) / 1000
        count[hour] += 1
    return sorted(salt.items()), sorted(count.items())


def to_statistics(rows: list[tuple[datetime, float]], base_sum: float) -> list[StatisticData]:
    total = base_sum
    statistics = []
    for start, value in rows:
        total += value
        statistics.append(StatisticData(start=start, state=value, sum=total))
    return statistics


def statistic_id(device_id: str, kind: str) -> str:
    return f"{DOMAIN}:{kind}_{device_id}".lower()


class ErieHistory:
    """Keeps the external statistics in sync with Erie Connect."""

    def __init__(self, hass: HomeAssistant, api, entry: ConfigEntry) -> None:
        self._hass = hass
        self._api = ErieHistoryApi(api)
        self._lock = asyncio.Lock()
        device_id = str(entry.data[CONF_DEVICE_ID])
        name = entry.data.get(CONF_DEVICE_NAME) or "Erie"
        self.water = self._metadata(device_id, "water", f"{name} water", UnitOfVolume.LITERS, VolumeConverter.UNIT_CLASS)
        self.salt = self._metadata(device_id, "salt", f"{name} salt used", UnitOfMass.KILOGRAMS, MassConverter.UNIT_CLASS)
        self.regenerations = self._metadata(device_id, "regenerations", f"{name} regenerations", None, None)

    @staticmethod
    def _metadata(device_id, kind, name, unit, unit_class) -> StatisticMetaData:
        return StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=name,
            source=DOMAIN,
            statistic_id=statistic_id(device_id, kind),
            unit_class=unit_class,
            unit_of_measurement=unit,
        )

    async def async_run(self, _now: datetime | None = None) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            now = dt_util.utcnow()
            for name, step in (("water", self._async_import_water), ("regenerations", self._async_import_regenerations)):
                try:
                    await step(now)
                except Exception as err:  # noqa: BLE001 - retried on the next run
                    _LOGGER.warning("%s: importing %s history failed (%s)", DOMAIN, name, type(err).__name__)

    async def _async_last(self, metadata: StatisticMetaData) -> tuple[datetime, float] | None:
        sid = metadata["statistic_id"]
        last = await get_instance(self._hass).async_add_executor_job(
            get_last_statistics, self._hass, 1, sid, True, {"sum"}
        )
        if not last.get(sid):
            return None
        row = last[sid][0]
        return dt_util.utc_from_timestamp(row["start"]), row["sum"] or 0

    def _add(self, metadata: StatisticMetaData, rows, base_sum: float) -> None:
        if rows:
            async_add_external_statistics(self._hass, metadata, to_statistics(rows, base_sum))
            _LOGGER.debug("%s: imported %d rows into %s", DOMAIN, len(rows), metadata["statistic_id"])

    async def _async_import_water(self, now: datetime) -> None:
        last = await self._async_last(self.water)
        if last is None:
            rows = await self._hass.async_add_executor_job(backfill_water_rows, self._api, now, API_PAUSE)
            self._add(self.water, rows, 0)
        else:
            start, base = last
            rows = await self._hass.async_add_executor_job(hourly_rows, self._api, start + HOUR, cutoff(now))
            self._add(self.water, rows, base)

    async def _async_import_regenerations(self, now: datetime) -> None:
        events = await self._hass.async_add_executor_job(self._api.regenerations)
        for metadata, pick in ((self.salt, 0), (self.regenerations, 1)):
            last = await self._async_last(metadata)
            start, base = (last[0] + HOUR, last[1]) if last else (None, 0)
            rows = regeneration_rows(events, start, cutoff(now))[pick]
            self._add(metadata, rows, base)
