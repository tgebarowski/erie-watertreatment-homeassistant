"""Erie IQ26 Water Treatment integration"""

import logging
import voluptuous as vol
import asyncio

from datetime import timedelta

import homeassistant.helpers.config_validation as cv
# Import the device class from the component that you want to support
from homeassistant.const import CONF_HOST, CONF_ACCESS_TOKEN, CONF_USERNAME

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import (
    CONF_ACCESS_TOKEN,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers import entity
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_component import EntityComponent

from erie_connect.client import ErieConnect


from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import aiohttp_client, entity_registry, update_coordinator


from .const import (
    DOMAIN,
    COORDINATOR,
    API,
    SCAN_INTERVAL,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_ID,
    CONF_UID,
    CONF_EXPIRY,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME    
)

from .api import call_with_relogin
from .history import HISTORY_INTERVAL, ErieHistory

PLATFORMS = ["sensor", "binary_sensor"]

_LOGGER = logging.getLogger(__name__)
urllib3_logger = logging.getLogger('urllib3')
urllib3_logger.setLevel(logging.CRITICAL)

CONFIG_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ACCESS_TOKEN): cv.string,
    }
)

CONFIG_SCHEMA = vol.Schema(
    {DOMAIN: vol.Schema(vol.All(cv.ensure_list, [CONFIG_SCHEMA]))},
    extra=vol.ALLOW_EXTRA,
)

async def async_setup(hass, config):
    _LOGGER.debug(f'{DOMAIN}: async_setup')

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Normalize legacy numeric device IDs stored as config-entry unique IDs."""
    if entry.version > 2:
        return False

    hass.config_entries.async_update_entry(
        entry,
        unique_id=str(entry.unique_id),
        version=2,
    )
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    api = ErieConnect(entry.data[CONF_EMAIL],
                      entry.data[CONF_PASSWORD],
                      ErieConnect.Auth(entry.data[CONF_ACCESS_TOKEN],
                                       entry.data[CONF_CLIENT_ID],
                                       entry.data[CONF_UID],
                                       entry.data[CONF_EXPIRY]),
                      ErieConnect.Device(entry.data[CONF_DEVICE_ID],
                                         entry.data[CONF_DEVICE_NAME]))
    # erie-connect 0.4.4 ships with debug output on, which prints API
    # responses and access tokens to stdout (the container log).
    api._debugmode = False
    # Make sure coordinator is initialized.
    await create_coordinator(hass, api)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Import usage, salt and regeneration history into long-term statistics:
    # once in full, then hourly for new data.
    history = ErieHistory(hass, api, entry)
    entry.async_on_unload(
        async_track_time_interval(hass, history.async_run, HISTORY_INTERVAL)
    )
    entry.async_create_background_task(hass, history.async_run(), f"{DOMAIN} history import")

    return True
    

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

async def get_coordinator(hass):
    return hass.data[DOMAIN]


def _optional(api, fn):
    """Fetch data that only feeds extra sensors; failure must not fail the update."""
    try:
        return call_with_relogin(api, fn).content
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("%s: optional fetch failed (%s)", DOMAIN, type(err).__name__)
        return None


def _fetch(api):
    """Read all endpoints, signing in again once if the token expired."""
    info = call_with_relogin(api, api.info).content
    dashboard = call_with_relogin(api, api.dashboard).content
    return info, dashboard, _optional(api, api.flow), _optional(api, api.settings)


def _volume(value):
    """'1497744 L' -> '1497744'."""
    return str(value).split()[0] if value is not None else None


def parse_data(info, dashboard, flow, settings) -> dict:
    """Flatten the API responses into what the entities read."""
    status = dashboard.get("status") or {}
    device_settings = (settings or {}).get("settings") or {}
    hardness_unit = (device_settings.get("hard_units") or {}).get("value")
    return {
        "last_regeneration": info.get("last_regeneration"),
        "nr_regenerations": info.get("nr_regenerations"),
        "last_maintenance": info.get("last_maintenance"),
        "total_volume": _volume(info.get("total_volume")),
        "serial": info.get("serial"),
        "software": (info.get("software") or "").strip() or None,
        "warnings": dashboard.get("warnings") or [],
        "remaining_capacity": _volume(status.get("extra")),
        "days_until_regeneration": status.get("days_remaining"),
        "holiday_mode": dashboard.get("holiday_mode"),
        "flow_rate": (flow or {}).get("flow"),
        "hardness": device_settings.get("install_hardness"),
        "hardness_unit": HARDNESS_UNITS.get(hardness_unit, hardness_unit),
    }


HARDNESS_UNITS = {"°d": "°dH", "°f": "°fH", "PPM": "ppm"}

async def create_coordinator(hass, api):
    """Get the data update coordinator."""
    if DOMAIN in hass.data:
        return hass.data[DOMAIN]

    async def async_fetch_info():
        """Fetch data from API endpoint.
        This is the place to pre-process the data to lookup tables
        so entities can quickly look up their data.
        """
        try:
            async with asyncio.timeout(120):
                responses = await hass.async_add_executor_job(_fetch, api)
            return parse_data(*responses)
        except Exception as err:
            # Avoid logging API responses or credentials while retaining a useful error type.
            raise UpdateFailed(
                f"{DOMAIN} data refresh failed ({type(err).__name__})"
            ) from None

        
    hass.data[DOMAIN] = DataUpdateCoordinator(
        hass,
        _LOGGER,
        # Name of the data. For logging purposes.
        name=DOMAIN,
        update_method=async_fetch_info,
        # Polling interval. Will only be polled if there are subscribers.
        update_interval=timedelta(seconds=120),
    )

    # Fetch initial data so we have data when entities subscribe
    await hass.data[DOMAIN].async_refresh()
    return hass.data[DOMAIN]  
