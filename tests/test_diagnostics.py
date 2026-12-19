"""Tests for explicitly captured Hydros diagnostics."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import HomeAssistantError
from pyhydros2 import DeviceState, HydrosAPIError, LogSeriesInfo

from custom_components.hydros.button import HydrosDebugSampleButton, async_setup_entry
from custom_components.hydros.diagnostics import (
    async_capture_debug_sample,
    async_get_config_entry_diagnostics,
)


def make_device():
    state = DeviceState({
        "time": "now",
        "version": "1.0",
        "Input": {
            "Alkalinity": {"value": 9.3, "timestamp": 123, "pollToken": "secret"},
            "Samp pH": {"value": 8.1},
        },
        "Output": {"Pump": {"valueState": 10000}},
        "health": {"ipAddress": "private"},
    })
    series = LogSeriesInfo("Alkalinity", "DKH", "analog")
    client = SimpleNamespace(query_logs=AsyncMock(return_value=SimpleNamespace(
        series={"Alkalinity": SimpleNamespace(
            type="DKH", sensor_type="analog", points=[(4, 9.3), (2, 9), (1, 8), (3, 9.1)]
        )}
    )))
    return SimpleNamespace(
        device_id="device-1",
        name="Reef",
        device_type="collective",
        state_coordinator=SimpleNamespace(data=state, last_update_success=True),
        log_series=[series],
        client=client,
        override_metadata=[],
        debug_sample=None,
    )


@pytest.mark.asyncio
async def test_capture_preserves_raw_inputs_and_recent_logs():
    device = make_device()

    assert await async_capture_debug_sample(device) is True
    sample = device.debug_sample
    assert sample["state"]["Input"]["Alkalinity"] == {
        "value": 9.3, "timestamp": 123, "pollToken": "**REDACTED**"
    }
    assert sample["log_series"][0]["type"] == "DKH"
    assert sample["device_name"] == "Reef"
    assert sample["recent_analog_logs"]["Alkalinity"]["points"] == [
        [2, 9], [3, 9.1], [4, 9.3]
    ]
    assert "health" not in sample["state"]
    kwargs = device.client.query_logs.await_args.kwargs
    assert kwargs == {"resolution": "10m", "names": ["Alkalinity"]}
    start, end = device.client.query_logs.await_args.args
    assert end - start == 24 * 60 * 60 * 1000
    device.state_coordinator.data.raw["Input"]["Alkalinity"]["value"] = 1
    assert sample["state"]["Input"]["Alkalinity"]["value"] == 9.3


@pytest.mark.asyncio
async def test_log_failure_still_captures_state(caplog):
    device = make_device()
    device.client.query_logs.side_effect = HydrosAPIError("logs failed")

    assert await async_capture_debug_sample(device) is False
    assert "recent_analog_logs_error" in device.debug_sample
    assert device.debug_sample["state"]["Input"]["Alkalinity"]["value"] == 9.3
    assert "Could not capture recent Hydros analog logs" in caplog.text


@pytest.mark.asyncio
async def test_no_state_rejects_capture():
    device = make_device()
    device.state_coordinator.last_update_success = False

    with pytest.raises(HomeAssistantError, match="No current Hydros state"):
        await async_capture_debug_sample(device)
    assert device.debug_sample is None
    device.client.query_logs.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_state_rejects_capture():
    device = make_device()
    device.state_coordinator.data = None

    with pytest.raises(HomeAssistantError, match="No current Hydros state"):
        await async_capture_debug_sample(device)
    assert device.debug_sample is None


@pytest.mark.asyncio
async def test_no_analog_series_does_not_query_logs():
    device = make_device()
    device.log_series = []

    assert await async_capture_debug_sample(device) is True
    assert device.debug_sample["recent_analog_logs"] == {}
    device.client.query_logs.assert_not_awaited()


@pytest.mark.asyncio
async def test_diagnostics_only_contains_captured_devices():
    captured, other = make_device(), make_device()
    await async_capture_debug_sample(captured)
    hass = SimpleNamespace(data={"hydros": {"entry": {"devices": {
        "first": captured, "second": other
    }}}})

    result = await async_get_config_entry_diagnostics(hass, SimpleNamespace(entry_id="entry"))
    assert result["samples"] == [captured.debug_sample]
    assert "device-1" not in str(result)


@pytest.mark.asyncio
async def test_button_setup_and_notification(monkeypatch):
    device = make_device()
    hass = SimpleNamespace(data={"hydros": {"entry": {"devices": {"one": device}}}})
    add_entities = Mock()
    notify = Mock()
    monkeypatch.setattr(
        "custom_components.hydros.button.persistent_notification.async_create", notify
    )

    await async_setup_entry(hass, SimpleNamespace(entry_id="entry"), add_entities)
    button = add_entities.call_args.args[0][0]
    assert isinstance(button, HydrosDebugSampleButton)
    button.hass = hass
    await button.async_press()
    assert device.debug_sample is not None
    assert "Download diagnostics" in notify.call_args.args[1]


@pytest.mark.asyncio
async def test_button_reports_partial_sample(monkeypatch):
    device = make_device()
    device.client.query_logs.side_effect = HydrosAPIError("logs failed")
    notify = Mock()
    monkeypatch.setattr(
        "custom_components.hydros.button.persistent_notification.async_create", notify
    )
    button = HydrosDebugSampleButton(device)
    button.hass = SimpleNamespace()

    await button.async_press()
    assert device.debug_sample["recent_analog_logs_error"]
    assert "log query failed" in notify.call_args.args[1]
