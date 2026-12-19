"""Tests for Hydros sensors."""

from types import SimpleNamespace

import pytest
from pyhydros2 import DeviceState

from custom_components.hydros.sensor import HydrosAlertsSensor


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
