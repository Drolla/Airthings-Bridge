# Debugging

The commands are shown with the following alias, which runs them as user
airthings_bridge. `-v` logs debug information.

```
alias airthings-bridge='sudo -u airthings_bridge /opt/airthings_bridge/.venv/bin/airthings-bridge'
```

## Device communication

Check that the devices are in range and that their serial numbers are
correct:

```
airthings-bridge scan
```

```
Scanning during 10 s ...
Serial      Model             Address                                 RSSI
2930031376  Wave Plus         A4:DA:32:B9:53:C2                       -71
2930089521  Wave Plus         A4:DA:32:B9:3F:B6                       -83
2 Airthings device(s) found
```

Read the devices once, or repeatedly with `--period`:

```
airthings-bridge read 2930031376 2930089521 --period 60
```

```
21:30:12 2930031376 (Wave Plus): humidity=59.0, radon_st=34, radon_lt=46, temperature=22.48, ...
21:30:15 2930089521 (Wave Plus): humidity=63.0, radon_st=59, radon_lt=45, temperature=21.57, ...
```

Without a stable communication, it doesn't make sense to run the bridge.
Frequent root causes are a disabled Bluetooth interface, a device out of
range, or a wrong serial number.

After 5 failed readings in a row (e.g. empty battery), a device is read only
every 30 minutes, and its failures are logged as debug messages. Warnings
report the change, a daily reminder, and the recovery.

## Mail and MQTT

Send a test mail with the SMTP server of the configuration file:

```
airthings-bridge test-mail --config /opt/airthings_bridge/config.yaml --to me@home.com -v
```

Publish a test message to `<topic>/test` with the MQTT broker of the
configuration file (the message is not retained, and the bridge status is
not changed):

```
airthings-bridge test-mqtt --config /opt/airthings_bridge/config.yaml -v
```

A generic MQTT client (e.g. MQTT Explorer) shows the published messages.

## Matter

Check the Matter pairing state with the `/matter` HTTP request, and remove
all Matter pairings with the `matter-reset` command (with the bridge
stopped), see [Matter](matter.md#troubleshooting):

```
airthings-bridge matter-reset --config /opt/airthings_bridge/config.yaml
```

## Minimal configuration

Run the bridge with only the serial numbers. Without HTTP port, the bridge
logs debug information to the terminal:

```
airthings-bridge 2930031376 2930089521
```

## Logging

The bridge logs to the log file (`log`), or to stdout. The log file is kept
across restarts and is not rotated. The loggers are named
after the modules, e.g.:

| Logger                                   | Default level |
|------------------------------------------|---------------|
| `airthings_bridge`                       | WARNING       |
| `airthings_bridge.bridge`                | INFO (DEBUG without HTTP port) |
| `airthings_bridge.consumers.alerts`      | INFO (print alerts) |
| `airthings_bridge.airthings.common`      | WARNING (INFO on the console, shows the device discovery) |
| `airthings_bridge.consumers.mqtt`        | MQTT connection |
| `airthings_bridge.consumers.matter`      | Matter process (INFO), matter.js details (DEBUG, verbose) |
| `airthings_bridge.mail`                  | Mail sending |
| `airthings_bridge.web.server`            | HTTP requests (CSV generation time) |

`log_level` sets the level of all bridge loggers, without changing the other
logging settings, e.g.:

```
log: /var/log/airthings_bridge/airthings_bridge.log
log_level: info
```

`--log-level` does the same for one run, and overrides `log_level`:

```
airthings-bridge --config config.yaml --log-level info
```

The levels `warning` and `error` also suppress the print alerts, which are
logged at level INFO. The levels of the handlers of a logging configuration
still apply.

`log` can also be a Python logging configuration (`logging.config`
dictionary). This example corresponds to the default configuration with a
log file; change the levels as needed:

```
log:
    version: 1
    formatters:
      default:
        format: '%(asctime)s - %(name)13s[%(levelname)7s] - %(message)s'
        datefmt: '%Y-%m-%d %H:%M:%S'
    handlers:
      file:
        level: DEBUG
        formatter: default
        class: logging.FileHandler
        filename: /var/log/airthings_bridge/airthings_bridge.log
        encoding: utf8
        mode: a
    root:
      level: WARNING
      handlers: [file]
    loggers:
      airthings_bridge:
        level: WARNING
      airthings_bridge.bridge:
        level: INFO
      airthings_bridge.consumers.alerts:
        level: INFO
      airthings_bridge.airthings.common:
        level: DEBUG
```

## Diagnostics

The diagnostics timer logs the state of the system, the network and the
bridge every 2 minutes to the journal. After a failure, e.g. a Raspberry Pi
that was no longer reachable, it shows what changed before:

```
up=1h20m load=0.00 mem=263/415M swap=61M temp=46.7C throttled=0x0 disk=18% route=wlan0 gw_ping=2.90ms wlan0=connected ap=EC:F4:51:E3:6F:F4 ch=11 rate=130M signal=-58dBm bt_powered=yes bridge=active restarts=0 cpu=75s rss_node=123M rss_bridge=31M
```

`throttled` is the output of `vcgencmd get_throttled` (e.g. under-voltage),
`gw_ping` the ping time to the router, `cpu` the CPU time of the bridge
service, and `rss_*` the memory used by its processes.

Raspberry Pi OS keeps the journal only in memory, so it is lost at a reboot.
Store it on the SD card, limit its size, and write it every minute:

```
sudo mkdir -p /etc/systemd/journald.conf.d
printf "[Journal]\nStorage=persistent\nSystemMaxUse=100M\nSyncIntervalSec=1m\n" | sudo tee /etc/systemd/journald.conf.d/50-persistent-storage.conf
sudo systemctl restart systemd-journald
```

Install and start the timer:

```
sudo cp /opt/airthings_bridge/systemd/airthings_bridge_diag.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now airthings_bridge_diag.timer
```

Show the diagnostics of the current boot, or of the previous one after a
reboot. The full journal of the previous boot also shows the Wi-Fi state
changes (NetworkManager) and the kernel messages:

```
journalctl -t airthings_bridge_diag -b
journalctl -t airthings_bridge_diag -b -1
journalctl -b -1
```

## Wi-Fi watchdog

After a failed Wi-Fi handshake, NetworkManager asks for a new password. A
Raspberry Pi without screen has nobody to answer, so NetworkManager gives up
on the connection, and the Raspberry Pi stays offline until it is restarted.
The bridge keeps running and logging, but it is not reachable.

The Wi-Fi watchdog checks every 2 minutes (starting 5 minutes after the boot)
whether the router, the default gateway, answers a ping. It is silent while
the router answers. Otherwise it logs a warning, and acts:

* after 2 failed checks in a row, it activates the Wi-Fi connection again;
* after 5 failed checks in a row, it restarts NetworkManager.

It repeats these actions every 5 failed checks until the router answers
again, and then logs the recovery. Install it on a Raspberry Pi connected by
Wi-Fi (it runs as root, to restart NetworkManager):

```
sudo cp /opt/airthings_bridge/systemd/airthings_bridge_wifi_watchdog.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now airthings_bridge_wifi_watchdog.timer
```

Show the messages of the watchdog:

```
journalctl -t airthings_bridge_wifi_watchdog
```

## Emulation and developer mode

`--emulation` (or `emulation: True`) emulates the devices, which allows
testing the web UI, the logging, the alerts and MQTT without BLE. An empty
CSV file is pre-filled with emulated data.

`--developer` (or `developer: True`) enables the `/eval?<expression>` HTTP
request, which evaluates a Python expression, e.g.
`/eval?bridge.devices`. Never enable it on a network you don't trust.

## Development

```
pip install -e .[dev]
ruff check .
mypy
pytest
```
