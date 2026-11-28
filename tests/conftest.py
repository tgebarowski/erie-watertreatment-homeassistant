"""Test fixtures for the Erie Water Treatment integration."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

# Make tests/custom_components importable as the `custom_components` package.
sys.path.insert(0, str(Path(__file__).parent))

from custom_components.erie_watertreatment.const import (  # noqa: E402
    CONF_ACCESS_TOKEN,
    CONF_CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_EMAIL,
    CONF_EXPIRY,
    CONF_PASSWORD,
    CONF_UID,
    DOMAIN,
)
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

DEVICE_ID = 4242

INFO = {
    "last_regeneration": "2026-11-28T00:00:45+00:00",
    "nr_regenerations": "1327",
    "last_maintenance": "2026-03-12T09:30:00+00:00",
    "total_volume": "1497744 L",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The integration depends on the recorder, which must start before hass."""
    yield


@pytest.fixture
def api_state():
    """Mutable API payloads the mocked client returns."""
    return {"info": dict(INFO), "warnings": []}


@pytest.fixture
def mock_api(api_state):
    client = MagicMock()
    client.info.side_effect = lambda: SimpleNamespace(content=dict(api_state["info"]))
    client.dashboard.side_effect = lambda: SimpleNamespace(
        content={"warnings": list(api_state["warnings"])}
    )
    client.device = SimpleNamespace(id=DEVICE_ID, name="IQSoft 26")
    # History endpoints: no usage and no regenerations unless a test says so.
    client._get.side_effect = lambda path: SimpleNamespace(
        content=[] if path.endswith("/regenerations") else {"graph": []}
    )
    with patch(
        "custom_components.erie_watertreatment.ErieConnect", return_value=client
    ):
        yield client


@pytest.fixture
def config_entry():
    return MockConfigEntry(
        domain=DOMAIN,
        title=DOMAIN,
        version=2,
        unique_id=str(DEVICE_ID),
        data={
            CONF_EMAIL: "user@example.com",
            CONF_PASSWORD: "secret",
            CONF_ACCESS_TOKEN: "token",
            CONF_CLIENT_ID: "client",
            CONF_UID: "uid",
            CONF_EXPIRY: "0",
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_DEVICE_NAME: "IQSoft 26",
        },
    )
