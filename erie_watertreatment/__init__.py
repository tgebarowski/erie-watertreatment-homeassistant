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

    return True
    

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

async def get_coordinator(hass):
    return hass.data[DOMAIN]


def _fetch(api):
    """Read info and dashboard, signing in again once if the token expired.

    erie-connect 0.4.4 and earlier do not sign in again after a 401: they
    return None, or raise AttributeError while debug-logging it.
    """
    try:
        info, dashboard = api.info(), api.dashboard()
        if info is not None and dashboard is not None:
            return info, dashboard
    except Exception as err:  # noqa: BLE001 - any failure gets one fresh sign-in
        _LOGGER.debug("%s: fetch failed (%s), signing in again", DOMAIN, type(err).__name__)
    api.login()
    info, dashboard = api.info(), api.dashboard()
    if info is None or dashboard is None:
        raise UpdateFailed(f"{DOMAIN}: no data after signing in again")
    return info, dashboard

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
                response, response_dashboard = await hass.async_add_executor_job(_fetch, api)
            return {
                "last_regeneration": response.content["last_regeneration"],
                "nr_regenerations": response.content["nr_regenerations"],
                "last_maintenance": response.content["last_maintenance"],
                "total_volume": response.content["total_volume"].split()[0],
                "warnings": response_dashboard.content["warnings"]
            }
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
