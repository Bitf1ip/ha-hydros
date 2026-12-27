"""Tests for discovery and retrieval of log-only sampled inputs."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from pyhydros2 import DeviceState, HydrosAPIError, HydrosAuthError, LogSeriesInfo

from custom_components.hydros import _sampled_input_names
from custom_components.hydros.coordinator import HydrosSample, HydrosSampledCoordinator
from custom_components.hydros.sensor import HydrosAnalogInputSensor, async_setup_entry


def test_discovery_excludes_live_inputs_and_outputs():
    series = [
        LogSeriesInfo("Calcium", "Ca", "analog"),
        LogSeriesInfo("Tank pH", "pH", "analog"),
        LogSeriesInfo("Pump", "Pow", "analog"),
        LogSeriesInfo("Other pump", "Pow", "analog"),
        LogSeriesInfo("Leak", "Lek", "bool"),
        LogSeriesInfo("Calcium", "Ca", "analog"),
    ]
    state = DeviceState({"Input": {"Tank pH": {}}, "Output": {"Pump": {}}})
    overrides = [SimpleNamespace(name="Other pump")]
    assert _sampled_input_names(series, {s.name: s for s in series}, state, overrides) == [
        "Calcium"
    ]


@pytest.mark.asyncio
async def test_sensor_setup_creates_log_only_entity_without_duplicates():
    series = [
        LogSeriesInfo("Calcium", "Ca", "analog"),
        LogSeriesInfo("Tank pH", "pH", "analog"),
        LogSeriesInfo("Pump", "Pow", "analog"),
    ]
    state = DeviceState({"Input": {"Tank pH": {"probeValue": 8}}, "Output": {"Pump": {}}})
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=state),
        sampled_coordinator=SimpleNamespace(names=["Calcium"], data={}),
        log_series=series,
        override_metadata=[],
    )
    hass = SimpleNamespace(data={"hydros": {"entry": {"devices": {"one": device}}}})
    add_entities = Mock()
    await async_setup_entry(hass, SimpleNamespace(entry_id="entry"), add_entities)
    analog = [
        entity for entity in add_entities.call_args.args[0]
        if isinstance(entity, HydrosAnalogInputSensor)
    ]
    assert {entity.unique_id for entity in analog} == {"device-1-Calcium", "device-1-Tank pH"}


@pytest.mark.asyncio
async def test_daily_samples_use_bounded_windows_and_incremental_refresh(monkeypatch):
    now = datetime(2026, 12, 27, tzinfo=timezone.utc)
    monkeypatch.setattr("custom_components.hydros.coordinator.dt_util.utcnow", lambda: now)
    now_ms = int(now.timestamp() * 1000)
    day_ms = 86400 * 1000
    points = [
        (now_ms - 200 * day_ms, 400),
        (now_ms - day_ms, 420),
        (now_ms - 2 * day_ms, 0),
        (now_ms - 2 * day_ms, float("nan")),
        (now_ms - day_ms, True),
        (now_ms - day_ms, 10**400),
        (10**400, 123),
        (now_ms + day_ms, 999),
    ]

    async def query(start, end, *, resolution, names):
        assert resolution == "1d"
        assert names == ["Calcium"]
        assert end - start <= 90 * day_ms
        return SimpleNamespace(series={"Calcium": SimpleNamespace(points=points)})

    client = SimpleNamespace(query_logs=AsyncMock(side_effect=query))
    coordinator = HydrosSampledCoordinator(Mock(), client, ["Calcium"], "Reef")
    samples = await coordinator._async_update_data()
    assert samples == {"Calcium": HydrosSample(420.0, now_ms - day_ms)}
    assert client.query_logs.await_count == 1

    coordinator.data = samples
    client.query_logs.reset_mock()
    points[1] = (now_ms - day_ms, 425)
    assert await coordinator._async_update_data() == {
        "Calcium": HydrosSample(425.0, now_ms - day_ms)
    }
    assert client.query_logs.await_count == 1
    start, end = client.query_logs.await_args.args
    assert end - start == 7 * day_ms


@pytest.mark.asyncio
async def test_empty_daily_series_scans_one_year_only_once():
    client = SimpleNamespace(query_logs=AsyncMock(return_value=SimpleNamespace(series={})))
    coordinator = HydrosSampledCoordinator(Mock(), client, ["Calcium"], "Reef")
    coordinator.data = await coordinator._async_update_data()
    assert client.query_logs.await_count == 5
    client.query_logs.reset_mock()
    assert await coordinator._async_update_data() == {}
    assert client.query_logs.await_count == 1


@pytest.mark.asyncio
async def test_daily_query_batches_names_and_handles_commas():
    names = [f"Test {i}" for i in range(101)] + ["Test, extra"]

    async def query(start, end, *, resolution, names):
        assert names is None or len(names) <= 100
        selected = names if names is not None else ["Test 100", "Test, extra"]
        return SimpleNamespace(series={
            name: SimpleNamespace(points=[(end - 1, 1)]) for name in selected
        })

    client = SimpleNamespace(query_logs=AsyncMock(side_effect=query))
    coordinator = HydrosSampledCoordinator(Mock(), client, names, "Reef")
    result = await coordinator._async_update_data()
    assert set(result) == set(names)
    assert client.query_logs.await_count == 2
    assert client.query_logs.await_args_list[1].kwargs["names"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "expected"),
    [(HydrosAPIError("offline"), UpdateFailed), (HydrosAuthError("revoked"), ConfigEntryAuthFailed)],
)
async def test_sample_failures_preserve_retry_window(error, expected):
    client = SimpleNamespace(query_logs=AsyncMock(side_effect=error))
    coordinator = HydrosSampledCoordinator(Mock(), client, ["Calcium"], "Reef")
    coordinator.data = {"Calcium": HydrosSample(400, 1)}
    with pytest.raises(expected):
        await coordinator._async_update_data()
    assert coordinator._last_scan_ms is None
    assert coordinator.data == {"Calcium": HydrosSample(400, 1)}


def test_sampled_sensor_reports_bucket_not_exact_test_time():
    sampled = SimpleNamespace(
        names=["Calcium"], data={"Calcium": HydrosSample(420, 1798243200000)},
        last_update_success=True,
    )
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({}), last_update_success=True),
        sampled_coordinator=sampled,
    )
    sensor = HydrosAnalogInputSensor(device, "Calcium")
    assert sensor.native_value == 420
    assert sensor.extra_state_attributes == {
        "log_timestamp": "2026-12-26T00:00:00+00:00",
        "log_resolution": "1d",
        "source": "hydros_log",
    }
    assert sensor.available
    sampled.last_update_success = False
    assert not sensor.available


def test_live_value_takes_precedence_over_log_and_failed_log_poll():
    sampled = SimpleNamespace(
        names=["Calcium"], data={"Calcium": HydrosSample(420, 1798243200000)},
        last_update_success=False,
    )
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(
            data=DeviceState({"Input": {"Calcium": {"senseValue": 430}}}),
            last_update_success=True,
        ),
        sampled_coordinator=sampled,
    )
    sensor = HydrosAnalogInputSensor(device, "Calcium")
    assert sensor.native_value == 430
    assert sensor.extra_state_attributes is None
    assert sensor.available


def test_missing_live_value_does_not_fall_back_to_stale_log():
    sampled = SimpleNamespace(
        names=["Calcium"], data={"Calcium": HydrosSample(420, 1798243200000)},
        last_update_success=True,
    )
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(
            data=DeviceState({"Input": {"Calcium": {"senseValue": None}}}),
            last_update_success=True,
        ),
        sampled_coordinator=sampled,
    )
    sensor = HydrosAnalogInputSensor(device, "Calcium")
    assert sensor.native_value is None
    assert sensor.extra_state_attributes is None


def test_formerly_live_input_does_not_revert_to_a_stale_log_when_missing():
    sampled = SimpleNamespace(
        names=["Calcium"], data={"Calcium": HydrosSample(420, 1798243200000)},
        last_update_success=True,
    )
    coordinator = SimpleNamespace(data=DeviceState({}), last_update_success=True)
    device = SimpleNamespace(
        device_id="device-1", state_coordinator=coordinator, sampled_coordinator=sampled
    )
    sensor = HydrosAnalogInputSensor(device, "Calcium")
    assert sensor.native_value == 420
    coordinator.data = DeviceState({"Input": {"Calcium": {"senseValue": 430}}})
    assert sensor.native_value == 430
    coordinator.data = DeviceState({})
    assert sensor.native_value is None
    assert sensor.extra_state_attributes is None


@pytest.mark.asyncio
async def test_log_only_sensor_subscribes_to_both_coordinators():
    sampled = SimpleNamespace(
        names=["Calcium"], data={}, last_update_success=True,
        async_add_listener=Mock(return_value=Mock()),
    )
    state = SimpleNamespace(
        data=DeviceState({}), last_update_success=True,
        async_add_listener=Mock(return_value=Mock()),
    )
    sensor = HydrosAnalogInputSensor(
        SimpleNamespace(device_id="device-1", state_coordinator=state, sampled_coordinator=sampled),
        "Calcium",
    )
    sensor.async_write_ha_state = Mock()
    await sensor.async_added_to_hass()
    assert state.async_add_listener.call_count == 1
    sampled.async_add_listener.call_args.args[0]()
    sensor.async_write_ha_state.assert_called_once()


def test_log_salinity_uses_api_unit():
    sampled = SimpleNamespace(names=["Salt"], data={}, last_update_success=True)
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({}), last_update_success=True),
        sampled_coordinator=sampled,
    )
    assert HydrosAnalogInputSensor(device, "Salt", "Sal").native_unit_of_measurement == "PSU"
