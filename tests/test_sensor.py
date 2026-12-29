"""Tests for Hydros sensors."""

from types import SimpleNamespace

import pytest
from pyhydros2 import DeviceState

from custom_components.hydros.sensor import (
    HydrosAlertsSensor,
    HydrosAnalogInputSensor,
    _guess_analog_unit_and_class,
)


def alerts_sensor(raw):
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState(raw)),
    )
    return HydrosAlertsSensor(device)


def test_alerts_sensor_normal():
    sensor = alerts_sensor({})
    assert sensor.native_value == "Normal"
    assert sensor.extra_state_attributes == {"alerts": []}


@pytest.mark.parametrize("length", [20, 254, 255, 256, 453])
def test_alerts_sensor_state_length_and_full_attributes(length):
    message = "x" * (length - len("Tank: "))
    full_alert = f"Tank: {message}"
    sensor = alerts_sensor({"Input": {"Tank": {"alert": message}}})

    expected = full_alert if length <= 255 else full_alert[:254] + "…"
    assert sensor.native_value == expected
    assert len(sensor.native_value) <= 255
    assert sensor.extra_state_attributes == {"alerts": [full_alert]}


def test_alerts_sensor_keeps_all_joined_alerts():
    inputs = {f"Input {i}": {"alert": "x" * 40} for i in range(12)}
    sensor = alerts_sensor({"Input": inputs})
    alerts = [f"{name}: {payload['alert']}" for name, payload in inputs.items()]
    summary = " | ".join(alerts)

    assert sensor.native_value == summary[:254] + "…"
    assert sensor.extra_state_attributes == {"alerts": alerts}


@pytest.mark.parametrize(
    ("payload", "value"),
    [
        ({"value": 9.3, "time": 1795281540}, 9.3),
        ({"value": 0}, 0),
        ({"value": "9.30"}, 9.3),
        ({"senseValue": 5, "probeValue": 6, "value": 7}, 5),
        ({"senseValue": None, "probeValue": 6, "value": 7}, 6),
        ({}, None),
    ],
)
def test_analog_input_state_values(payload, value):
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({"Input": {"Alkalinity": payload}})),
        sampled_coordinator=None,
    )
    sensor = HydrosAnalogInputSensor(device, "Alkalinity")
    assert sensor.native_value == value


def test_sampled_state_timestamp():
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({
            "Input": {"Alkalinity": {"value": 9.3, "time": 1795281540}}
        })),
        sampled_coordinator=None,
    )
    sensor = HydrosAnalogInputSensor(device, "Alkalinity")
    assert sensor.extra_state_attributes == {
        "sample_time": "2026-11-21T17:19:00+00:00",
        "source": "hydros_state",
    }


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "not a number", {}])
def test_invalid_sampled_values_are_reported_once_and_remain_unknown(value, caplog):
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({
            "Input": {"Alkalinity": {"value": value}}
        })),
        sampled_coordinator=None,
    )
    sensor = HydrosAnalogInputSensor(device, "Alkalinity")
    assert sensor.native_value is None
    assert sensor.native_value is None
    assert caplog.text.count("Invalid sampled value reported") == 1


@pytest.mark.parametrize("timestamp", [None, True, float("nan"), 10**400, "bad"])
def test_invalid_sampled_timestamp_does_not_break_sensor(timestamp):
    device = SimpleNamespace(
        device_id="device-1",
        state_coordinator=SimpleNamespace(data=DeviceState({
            "Input": {"Alkalinity": {"value": 9.3, "time": timestamp}}
        })),
        sampled_coordinator=None,
    )
    sensor = HydrosAnalogInputSensor(device, "Alkalinity")
    assert sensor.native_value == 9.3
    assert sensor.extra_state_attributes is None


@pytest.mark.parametrize(
    ("name", "unit"),
    [
        ("Samp SAL", "ppt"),
        ("SAL temperature", "°C"),
        ("Waste disposal flow", "L/h"),
        ("Phosphate", "ppm"),
        ("Phos", "ppm"),
        ("Phos Test", "ppm"),
        ("Sump pH", "pH"),
        ("Calcium", "ppm"),
        ("Magnesium", "ppm"),
        ("Nitrate", "ppm"),
        ("Alkalinity", "dKH"),
    ],
)
def test_analog_unit_hints(name, unit):
    assert _guess_analog_unit_and_class(name)[0] == unit
