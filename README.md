# Airthings Bridge to Wifi/LAN, MQTT and Matter

[![Airthings](https://img.shields.io/badge/devices-Airthings-0072CE)](docs/devices.md)
[![MQTT](https://img.shields.io/badge/interface-MQTT-660066?logo=mqtt)](docs/configuration.md#mqtt-publishing)
[![Matter](https://img.shields.io/badge/interface-Matter-333333)](docs/matter.md)
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

The Airthings Bridge is the successor of the
[Wave Plus Bridge](https://github.com/Drolla/WavePlus_Bridge) (version 1.x),
forked from it for version 2.0.

> 🟡 **Status:** tested with three Wave Plus devices running simultaneously.
> The other [supported devices](docs/devices.md) have not been tested
> physically. The MQTT publishing has been tested with a Mosquitto broker.
> The Matter bridge has been tested with the three Wave Plus devices, Google
> Home, the Open Home Foundation Matter Server and
> [PHC](https://github.com/Drolla/phc).

The Airthings Bridge connects one or multiple
**Airthings** sensors to the **Wifi/LAN** network, using a **Raspberry Pi**
with Bluetooth Low Energy (BLE):

* Reading of the sensors in a configurable interval
* Web page with the current values and graphs, and a JSON API
* Logging of the sensor data in a CSV file
* Mail alerts with flexible alert conditions
* Publishing of the sensor data to an MQTT broker
* Matter bridge, exposing the sensors as air quality sensors to Matter
  controllers like Google Home, Apple Home or Home Assistant

Supported devices: Wave Plus, Wave Radon, Wave Mini, Wave Gen 1, Wave
Enhance and Corentium Home 2, see [Devices](docs/devices.md).

The bridge runs with Python 3.11 or later, as systemd service.

![Concept picture](docs/Concept.png)

## Quick start

On a Raspberry Pi with Raspberry Pi OS, prepare Bluetooth (log in again
after adding yourself to the `bluetooth` group):

```
sudo apt install -y python3-venv git
sudo rfkill unblock bluetooth
sudo usermod -aG bluetooth $USER
```

Install the bridge, find your devices, and run it with a serial number
listed by `scan`:

```
git clone https://github.com/Drolla/Airthings-Bridge.git
cd Airthings-Bridge
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/airthings-bridge scan
.venv/bin/airthings-bridge "2930123456, office" --port 8080 --csv office.csv
```

`"2930123456, office"` is the serial number of a device, followed by an
optional name used in the web UI, the CSV file, MQTT and Matter. Several
devices are given as several arguments.

Then open http://\<Raspberry Pi address\>:8080.

[Installation](docs/installation.md) explains the permanent installation as
a service, with a configuration file for several devices, mail alerts, MQTT,
Matter, logging, etc. (see [Configuration](docs/configuration.md)).

## Documentation

* [Installation](docs/installation.md): Raspberry Pi, installation, service,
  upgrade from version 1.x
* [Configuration](docs/configuration.md): command line, YAML file, CSV file,
  mail alerts, MQTT, Matter, HTTP requests
* [Matter](docs/matter.md): exposed values, installation, pairing
* [Devices](docs/devices.md): supported devices and their values
* [Debugging](docs/debugging.md): device communication, mail, MQTT, logging
* [Changelog](CHANGELOG.md)

## License

MIT, see [LICENSE](LICENSE). The device access is based on
[waveplus-reader](https://github.com/Airthings/waveplus-reader) and
[airthings-ble](https://github.com/Airthings/airthings-ble) (MIT), the web UI
uses [Dygraphs](https://dygraphs.com) (MIT) and
[qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) (MIT),
the Matter bridge [matter.js](https://github.com/project-chip/matter.js)
(Apache 2.0).
