"""Expired Erie Connect tokens must not cost a failed poll."""

import json
from unittest.mock import MagicMock, patch

from erie_connect.client import ErieConnect
from homeassistant.const import STATE_UNAVAILABLE
from requests import Response

from .conftest import INFO

TOTAL = "sensor.erie_watertreatment_total_volume"
LOGIN_HEADERS = {"Access-Token": "fresh", "Client": "c", "Uid": "u", "Expiry": "9999999999"}


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_none_from_expired_token_signs_in_and_recovers(hass, mock_api, api_state, config_entry):
    ok = mock_api.info.side_effect
    mock_api.info.side_effect = [None, ok()]

    await _setup(hass, config_entry)

    mock_api.login.assert_called_once()
    assert hass.states.get(TOTAL).state == "1497744"


async def test_exception_signs_in_and_recovers(hass, mock_api, config_entry):
    ok = mock_api.info.side_effect
    mock_api.info.side_effect = [AttributeError("content"), ok()]

    await _setup(hass, config_entry)

    mock_api.login.assert_called_once()
    assert hass.states.get(TOTAL).state == "1497744"


async def test_still_failing_after_sign_in_marks_unavailable(hass, mock_api, config_entry):
    mock_api.info.side_effect = None
    mock_api.info.return_value = None

    await _setup(hass, config_entry)

    assert hass.states.get(TOTAL).state == STATE_UNAVAILABLE


def _http(status, body=None, headers=None):
    r = Response()
    r.status_code = status
    r._content = json.dumps(body or {}).encode()
    r.url = "https://example.test"
    r.headers.update(headers or {})
    return r


async def test_real_client_with_expired_stored_token(hass, config_entry):
    """The startup case: the token saved in the config entry has expired."""
    session = MagicMock()

    def get(url, headers=None, **kwargs):
        if headers.get("Access-Token") != "fresh":
            return _http(401)
        if url.endswith("/info"):
            return _http(200, dict(INFO))
        return _http(200, {"warnings": []})

    session.get.side_effect = get
    session.post.return_value = _http(200, headers=LOGIN_HEADERS)

    def build(*args):
        client = ErieConnect(*args)
        client._session = session
        return client

    with patch("custom_components.erie_watertreatment.ErieConnect", side_effect=build) as cls:
        cls.Auth, cls.Device = ErieConnect.Auth, ErieConnect.Device
        await _setup(hass, config_entry)

    assert session.post.call_count == 1
    assert hass.states.get(TOTAL).state == "1497744"
