"""Tests for parent and controller device registration."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pyhydros2 import DeviceState

from custom_components.hydros.coordinator import HydrosDevice
from custom_components.hydros.sensor import HydrosControllerSensor, async_setup_entry


class NonMappingDeviceInfo:
    """Model the newer DeviceInfo without supporting deprecated mapping access."""

    def __init__(self, **fields):
        self.fields = fields

    def keys(self):
        raise AssertionError("DeviceInfo must not be unpacked")


@pytest.mark.asyncio
@pytest.mark.parametrize("modern_device_info", [False, True])
@pytest.mark.parametrize("device_type", ["Collective", ""])
async def test_controller_registration_uses_shared_parent_fields(
    monkeypatch, modern_device_info, device_type
):
    if modern_device_info:
        monkeypatch.setattr("custom_components.hydros.coordinator.DeviceInfo", NonMappingDeviceInfo)
        monkeypatch.setattr("custom_components.hydros.sensor.DeviceInfo", NonMappingDeviceInfo)

    device = HydrosDevice(
        device_id="collective-id",
        name="Reef",
        device_type=device_type,
        client=Mock(),
        state_coordinator=SimpleNamespace(data=DeviceState({
            "health": {"node-1": {"temperatureI": 200}}
        })),
        dosing_coordinator=Mock(),
        awc_event_coordinator=Mock(),
    )
    hass = SimpleNamespace(data={"hydros": {"entry": {"devices": {"id": device}}}})
    registry = SimpleNamespace(
        async_get_or_create=Mock(return_value=SimpleNamespace(id="parent-registry-id"))
    )
    monkeypatch.setattr("custom_components.hydros.sensor.dr.async_get", Mock(return_value=registry))
    add_entities = Mock()

    await async_setup_entry(hass, SimpleNamespace(entry_id="entry"), add_entities)

    fields = {
        "identifiers": {("hydros", "collective-id")},
        "name": "Reef",
        "manufacturer": "CoralVue Hydros",
        "model": device_type or None,
    }
    registry.async_get_or_create.assert_called_once_with(config_entry_id="entry", **fields)
    parent_info = device.device_info
    assert (parent_info.fields if modern_device_info else parent_info) == fields
    controller = next(
        entity for entity in add_entities.call_args.args[0]
        if isinstance(entity, HydrosControllerSensor)
    )
    controller_info = controller.device_info
    child_fields = controller_info.fields if modern_device_info else controller_info
    assert child_fields["via_device_id"] == "parent-registry-id"
    assert child_fields["identifiers"] == {("hydros", "collective-id-node-1")}
