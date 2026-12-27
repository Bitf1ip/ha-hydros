"""Capture and download diagnostic samples without exposing API credentials."""

from __future__ import annotations

import logging
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pyhydros2 import HydrosAPIError

from .const import DOMAIN
from .coordinator import HydrosDevice

_LOGGER = logging.getLogger(__name__)
_REDACT = {
    "password", "token", "pollToken", "pollUrl", "providerKey", "deviceKey",
    "provider_key", "device_key", "authorization", "Authorization", "api_key",
    "owner", "deviceId", "device_id", "thingName", "ip", "ipAddress", "mac",
    "macAddress", "ssid",
}


async def async_capture_debug_sample(device: HydrosDevice) -> bool:
    """Capture the current snapshot, recent values, and log-series discovery."""
    state = device.state_coordinator.data
    if state is None or not device.state_coordinator.last_update_success:
        raise HomeAssistantError("No current Hydros state is available to capture")

    now = dt_util.utcnow()
    sample: dict[str, Any] = {
        "captured_at": now.isoformat(),
        "device_name": device.name,
        "device_type": device.device_type,
        "state": deepcopy({
            key: state.raw[key]
            for key in ("time", "version", "Input", "Output")
            if key in state.raw
        }),
        "log_series": [asdict(series) for series in device.log_series],
        "sampled_inputs": (
            list(device.sampled_coordinator.names) if device.sampled_coordinator else []
        ),
        "log_series_by_resolution": {},
        "recent_analog_logs": {},
    }
    analog_names = [series.name for series in device.log_series if series.sensor_type == "analog"]
    logs_available = True
    for index in range(0, len(analog_names), 40):
        batch = analog_names[index:index + 40]
        names_filter = None if any("," in name for name in batch) else batch
        try:
            result = await device.client.query_logs(
                int((now - timedelta(days=1)).timestamp() * 1000),
                int(now.timestamp() * 1000),
                resolution="10m",
                names=names_filter,
            )
        except HydrosAPIError as err:
            _LOGGER.warning("Could not capture recent Hydros analog logs: %s", err)
            sample["recent_analog_logs_error"] = (
                "The recent analog logs could not be retrieved; see Home Assistant logs."
            )
            logs_available = False
        else:
            sample["recent_analog_logs"].update({
                name: {
                    "type": series.type,
                    "sensor_type": series.sensor_type,
                    "points": [
                        list(point)
                        for point in sorted(series.points, key=lambda point: point[0])[-3:]
                    ],
                }
                for name, series in result.series.items()
                if name in batch
            })

    for resolution, days in (("10m", 30), ("2h", 90), ("1d", 365), ("events", 90)):
        try:
            discovery = await device.client.discover_log_series(
                start=int((now - timedelta(days=days)).timestamp() * 1000),
                end=int(now.timestamp() * 1000),
                resolution=resolution,
            )
        except HydrosAPIError as err:
            _LOGGER.warning("Could not discover Hydros %s diagnostic series: %s", resolution, err)
            sample["log_series_by_resolution"][resolution] = {
                "error": "Discovery failed; see Home Assistant logs."
            }
            logs_available = False
        else:
            sample["log_series_by_resolution"][resolution] = {
                "lookback_days": days,
                "series": [asdict(series) for series in discovery.series],
            }

    device.debug_sample = async_redact_data(sample, _REDACT)
    return logs_available


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return only explicitly captured samples, never configuration or sessions."""
    devices: dict[str, HydrosDevice] = hass.data[DOMAIN][entry.entry_id]["devices"]
    return {
        "samples": [
            device.debug_sample for device in devices.values() if device.debug_sample is not None
        ],
        "instructions": "Press Capture debug sample on a Hydros device to include it here.",
    }
