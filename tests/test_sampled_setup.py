"""Tests for sampled-input discovery during integration setup."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from pyhydros2 import DeviceState, HydrosAPIError, HydrosAuthError, LogSeriesInfo

from custom_components.hydros import async_setup_entry


def setup_mocks(monkeypatch, daily_result):
    p_h = LogSeriesInfo("Tank pH", "pH", "analog")
    client = SimpleNamespace(
        get_device=AsyncMock(return_value=SimpleNamespace(type="collective")),
        get_override_metadata=AsyncMock(return_value=[SimpleNamespace(name="Pump", commands={})]),
        discover_log_series=AsyncMock(side_effect=[SimpleNamespace(series=[p_h]), daily_result]),
    )
    state = SimpleNamespace(
        data=DeviceState({"Input": {"Tank pH": {"probeValue": 8}}, "Output": {"Pump": {}}}),
        async_config_entry_first_refresh=AsyncMock(),
    )
    supplemental = SimpleNamespace(async_refresh=AsyncMock())
    sampled = SimpleNamespace(async_refresh=AsyncMock(), names=[])
    sampled_factory = Mock(return_value=sampled)
    monkeypatch.setattr("custom_components.hydros.async_get_clientsession", Mock())
    monkeypatch.setattr("custom_components.hydros.HydrosClient", Mock(return_value=client))
    monkeypatch.setattr("custom_components.hydros._async_build_poller", AsyncMock())
    monkeypatch.setattr("custom_components.hydros.HydrosStateCoordinator", Mock(return_value=state))
    monkeypatch.setattr(
        "custom_components.hydros.HydrosDosingCoordinator", Mock(return_value=supplemental)
    )
    monkeypatch.setattr(
        "custom_components.hydros.HydrosAWCEventCoordinator", Mock(return_value=supplemental)
    )
    monkeypatch.setattr("custom_components.hydros.HydrosSampledCoordinator", sampled_factory)
    hass = SimpleNamespace(
        data={}, config_entries=SimpleNamespace(async_forward_entry_setups=AsyncMock())
    )
    entry = SimpleNamespace(entry_id="entry", data={"devices": [{
        "device_id": "id", "name": "Reef", "provider_key": "p", "device_key": "d"
    }]})
    return hass, entry, client, sampled, sampled_factory


@pytest.mark.asyncio
async def test_setup_discovers_log_only_inputs(monkeypatch):
    daily = SimpleNamespace(series=[
        LogSeriesInfo("Calcium", "Ca", "analog"),
        LogSeriesInfo("Pump", "Pow", "analog"),
    ])
    hass, entry, client, sampled, factory = setup_mocks(monkeypatch, daily)

    assert await async_setup_entry(hass, entry)
    device = hass.data["hydros"]["entry"]["devices"]["id"]
    assert {series.name for series in device.log_series} == {"Tank pH", "Calcium", "Pump"}
    assert factory.call_args.args[2] == ["Calcium"]
    assert factory.call_args.kwargs["config_entry"] is entry
    sampled.async_refresh.assert_awaited_once()
    assert client.discover_log_series.await_args_list[1].kwargs["resolution"] == "1d"
    hass.config_entries.async_forward_entry_setups.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_preserves_live_sensors_when_daily_discovery_fails(monkeypatch, caplog):
    hass, entry, _, sampled, factory = setup_mocks(monkeypatch, HydrosAPIError("offline"))

    assert await async_setup_entry(hass, entry)
    device = hass.data["hydros"]["entry"]["devices"]["id"]
    assert [series.name for series in device.log_series] == ["Tank pH"]
    assert factory.call_args.args[2] == []
    assert "Could not discover historical Hydros inputs" in caplog.text
    sampled.async_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_reauthenticates_on_daily_discovery_auth_error(monkeypatch):
    hass, entry, _, _, _ = setup_mocks(monkeypatch, HydrosAuthError("revoked"))
    with pytest.raises(ConfigEntryAuthFailed):
        await async_setup_entry(hass, entry)
    assert hass.data == {}
