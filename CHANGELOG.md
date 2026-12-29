# Changelog

All notable changes are documented in this file. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [2.1.0] - 2026-12-29

### Added

- Configuration key `log_level` and option `--log-level` of the `run`
  command, which set the level of the bridge loggers, see
  [Debugging](docs/debugging.md#logging).
- `ready` in the `/matter` HTTP request. The web UI shows "Matter: starting"
  until the Matter bridge process is ready.
- Pairing of further Matter controllers from the web UI: the link "add a
  controller" opens the pairing for 15 minutes (POST `/matter/pairing`), see
  [Matter](docs/matter.md#pairing).
- Diagnostics timer (`systemd/airthings_bridge_diag.timer`), which logs the
  state of the system, the network and the bridge to the journal every 2
  minutes, see [Debugging](docs/debugging.md#diagnostics).
- Wi-Fi watchdog (`systemd/airthings_bridge_wifi_watchdog.timer`), which
  reconnects the Wi-Fi when the router is no longer reachable, see
  [Debugging](docs/debugging.md#wi-fi-watchdog).

### Changed

- The web UI is available sooner: the HTTP server starts before MQTT and
  Matter, the table shows all devices also before they are read, and a device
  shows its values as soon as it is read, not after all devices.
- The devices are read while MQTT and Matter start, so the Matter bridge goes
  online sooner. The consumers get the first readings once all have started.
- A device that couldn't be read 5 times in a row is read only every 30
  minutes, and its failures are logged as debug messages, with a daily
  reminder. See
  [Debugging](docs/debugging.md#device-communication).

### Fixed

- Matter storage not closed when the service is stopped (warning "Storage
  ... was not closed before process exit"): matter.js shut the Matter node
  down on SIGTERM by itself, in parallel with the bridge.
- When the CSV file is reloaded, an incomplete last row or trailing NUL bytes
  are cut off, and unreadable rows are skipped with a warning (logdb from
  phc).
- The storage lock of a Matter bridge process that doesn't run anymore is
  removed before the process starts, also if its PID belongs to another
  process.

## [2.0.0] - 2026-11-22

The Wave Plus Bridge becomes the Airthings Bridge.

### Added

- Support of the Wave Gen 1, Wave Mini, Wave Radon, Wave Enhance and
  Corentium Home 2, with the new values radon_week, radon_month, radon_year,
  noise and lux.
- Commands `scan`, `read`, `test-mail` and `test-mqtt`, see
  [Debugging](docs/debugging.md).
- `/meta` HTTP request with the measurements and devices. The web UI shows a
  graph per logged measurement, and units in the table of the current values.
- Installation with pip, and the `airthings-bridge` command.
- Configuration check at the start, with errors naming the invalid key.
- MQTT reconnection after a lost broker connection.
- Graceful stop: pending mails are sent, the MQTT status is set to Offline.
- Documentation in [docs/](docs), tests, and continuous integration.
- Matter bridge, exposing the devices as Matter air quality sensors (with
  matter.js), see [Matter](docs/matter.md). The web UI shows the Matter
  status and, while the bridge isn't paired, a pairing page. The
  `matter-reset` command removes the pairings.

### Changed

- Python 3.11 or later is required.
- BLE access by bleak instead of bluepy; the bridge runs without root.
- systemd service instead of the init.d service, running as user
  airthings_bridge.
- New paths: /opt/airthings_bridge (git clone, with the virtual environment
  in `.venv` and the configuration in `config.yaml`),
  /var/lib/airthings_bridge (CSV file) and /var/log/airthings_bridge (log file).
- The log file is kept across restarts, instead of being overwritten.
- The device discovery is shown when the bridge logs to the console.
- Logger names: `airthings_bridge.*` instead of `__main__` and `libs.*`.
- New CSV file format (logdb of the phc project), with a lower memory use.
  CSV files of version 1 are converted at the first start, and kept as
  `.v1.bak`.
- New `graph_decimations` format: `{<data age in seconds>: <factor>}`.
- Invalid values are omitted instead of being reported as 'N/A'.
- The battery level follows the discharge curves of airthings-ble.
- Print alerts don't require an SMTP server.
- Dygraph 2.2.1 is served by the bridge instead of a CDN.
- Single asyncio event loop instead of threads (aiohttp, aiomqtt,
  aiosmtplib).
- The libraries of the MQTT publishing and the mail alerts are only loaded
  if these features are configured.
- The `/eval` HTTP request is only available in developer mode.
- The `/` HTTP request redirects to the web UI.

### Removed

- The module demo programs (`waveplus.py`, `threadedsendmail.py`,
  `threadedmqttpublisher.py`), replaced by the new commands.

### Fixed

- Wrong units of the CO2 and VOC graphs.
- Negative Wave Plus temperatures.
- Retries and retry delay of the configuration were not applied.
- The alert trigger requirement check was not applied.
- Mail sending blocked after a failed mail.
- Crashes with emulation and without CSV file.
- Hanging stop while the MQTT broker was unreachable.

## [1.x]

Wave Plus Bridge, see [WavePlus_Bridge](https://github.com/Drolla/WavePlus_Bridge).
