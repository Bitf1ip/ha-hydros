# HA-Hydros (Custom Integration)

<img src="custom_components/hydros/logo.png" alt="Hydros DIY" width="300" />

## Getting your API keys

This integration uses CoralVue's official [HYDROS Public API](https://www.coralvuehydros.com/api/), which needs two keys:

1. **Provider key**: issued by CoralVue. Request one with the form at <https://www.coralvuehydros.com/api/#request-provider-key>. Individuals can request an unlisted provider key for personal use, such as this integration.
2. **Device key**: generated in the HYDROS app (Device Properties → Manage API Keys), one per device or collective. When generating it, select your provider key. Choose **read & write** permission if you want to control outputs from Home Assistant; a read-only key can only monitor.

Then add the integration in Home Assistant (**Settings → Devices & services → Add integration → HA-Hydros**) and enter both keys.

Treat both keys like passwords: don't share them or post them in issues or logs.

**Upgrading from a version that used your Hydros username and password?** Home Assistant asks you to re-authenticate. Enter a provider/device key pair for each collective you had configured. Existing entities, and their history, are moved over wherever a matching entity exists in the new API.

## Summary

Custom Home Assistant integration for Hydros controllers. It connects to the Hydros cloud API to expose inputs, outputs, dosing history, and device health in Home Assistant.

![Example](dashboard.png)

⚠️ DO NOT rely on this integration's automations for life-critical functions (e.g temperature control, pumps) or when equipment/property damage can occur (e.g flood).

⚠️ This integration requires internet to function and integrate with Hydros' cloud. Network issues will cause sensors to become unavailable (and automation to fail).

🛡️ Leverage Hydros' own controller features for such functions as they have built-in resiliency for network & power outages and built-in safeguards.

Example of good usage for this integration includes: long term metrics, triggering alerts, automation to non life supporting 3rd party devices (e.g light, smart switch).

## Capabilities

- **Config flow**: a provider key and device key per Hydros device or collective; several devices can share one entry.
- **Sensors**:
  - Inputs (temperature, probes, flow, triple-level float switches, etc.). Units are a best-effort guess from the input's name, since the API doesn't report them.
  - Sampled iV readings use the state value and, when reported, a `sample_time` attribute. Analog readings found only in daily logs (such as manually entered tests) use the latest daily-log point and expose its UTC `log_timestamp`. Daily data is a coarse summary: neither the value nor timestamp is guaranteed to represent the latest individual test.
  - Output measurements (power, voltage, current, frequency) and dosing pump reservoir levels.
  - Doser totals (**Dosed Today**) from the Hydros logs API.
  - Controller health per node (bus voltage/current, temperature, boot time, Wi-Fi/SD card status, self-tests).
  - Alerts summary, firmware version, and collective status.
- **Binary sensors**: on/off inputs (e.g. leak detectors) and a **Running** sensor per output.
- **Events**: an **AWC Activity** event entity reports ATO, Drain, and Fill start/stop transitions from the Hydros output logs. Fill and Drain stop events include the matching start time and runtime when both log records are available. Events are discovered during the next log poll (every 60 seconds); older history is seeded on startup without replaying historical transitions.
- **Controls** (need a read & write device key): output overrides (On/Off/Auto), variable output levels, operating mode, and output commands such as a doser's manual dose.
- **Refresh**: device state every 7 seconds; dosing totals and log-only sampled inputs every 5 minutes; AWC events every 60 seconds.

## Notes

- API keys are stored in Home Assistant's config entry storage (`.storage/core.config_entries`), unencrypted like every integration's credentials, so protect your Home Assistant backups. They aren't shown in the UI, logs, or entity attributes.
- The state-polling session is cached in `.storage/hydros.session.<device id>` so restarts don't exhaust the API's limit of 5 new sessions per hour. It's deleted when you remove the integration.
- Log-only analog series are discovered at setup from up to 365 days of daily logs, excluding known outputs. Because the API does not identify their purpose, some historical series may not be manual tests. Reload the integration to discover newly added series or rescan entries added more than seven days in the past. Log-only sensors become unavailable if their log refresh fails; a retained reading may be old, so check `log_timestamp`.
- Water-test units are best-effort guesses. The corrected phosphate (including `Phos`), alkalinity, calcium, magnesium, nitrate, and `SAL` guesses may change the unit of existing entities; review affected Home Assistant statistics after upgrading.

### Sharing a debug sample

1. Open the affected Hydros device in **Settings → Devices & services** and press **Capture debug sample** under Diagnostics. Capture each affected device separately.
2. From the HA-Hydros integration's three-dot menu, select **Download diagnostics** and attach the downloaded JSON to your issue.
3. Before sharing, inspect the file and remove anything private. It contains device, input and output names and raw values, device type and firmware, log-series metadata at several resolutions, and up to three recent analog log points per series from the last 24 hours. Home Assistant also adds system information and a list of custom integrations. Common credential and identifier fields are redacted, but arbitrary device data may contain other identifying information.

The button uses the latest existing state snapshot and makes read-only log and log-series discovery requests; it does not start a new polling session or control the device. If a request fails, the notification and file say so and the state sample is still available. Samples are kept in memory until the integration reloads or Home Assistant restarts. The diagnostics download includes only devices whose button was pressed during that time.

## ⚠️ Safety Warning & Disclaimer

HA-Hydros is provided “as is” and “with all faults”, without warranty of any kind, express or implied. The author makes no representations or guarantees regarding safety, suitability, accuracy, reliability, availability, or fitness for any particular purpose.

This software is not designed, tested, or intended for safety-critical, life-supporting, or fail-safe control systems. Do not rely on it for life-critical functions (e.g. temperature control, circulation, oxygenation) or for scenarios where equipment failure could result in property damage (e.g. floods, electrical hazards, or fire).

Use of this software is entirely at your own risk. Improper configuration, software defects, network outages, cloud service changes, or unexpected behavior may result in equipment malfunction, property damage, or loss of aquatic life.

Always validate behavior in a controlled or non-critical environment before enabling automations. For critical functions, use Hydros' native controller features, which are specifically designed with local control, redundancy, and safety safeguards.

In no event shall the author be liable for any direct, indirect, incidental, special, exemplary, or consequential damages arising from the use of, or inability to use, this software.

Nothing in this project constitutes professional, electrical, or safety advice.

This project is an independent, community-driven effort and is not affiliated with, authorized, maintained, or endorsed by CoralVue or Hydros. “Hydros” and “CoralVue” are trademarks of their respective owners and are used for identification purposes only.

## License

Licensed under MIT license
