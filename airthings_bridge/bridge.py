"""Bridge: polls the devices and passes the readings to the consumers.

Copyright (C) 2020-2026 Andreas Drollinger
See the file "LICENSE" for information on usage and redistribution of this
file, and for a DISCLAIMER OF ALL WARRANTIES.
"""

import asyncio
import contextlib
import dataclasses
import logging
import signal
import time
from typing import TYPE_CHECKING, Any

from airthings_bridge.airthings import AirthingsDevice, create_device
from airthings_bridge.config import Config
from airthings_bridge.consumers import Consumer
from airthings_bridge.emulation import EmulatedDevice
from airthings_bridge.errors import DeviceError
from airthings_bridge.measurements import MEASUREMENTS
from airthings_bridge.readings import Cycle, LiveState, Reading
from airthings_bridge.web.server import WebServer

if TYPE_CHECKING:
    from airthings_bridge.consumers.matter import MatterBridge
    from airthings_bridge.consumers.sensorlog import SensorLog

logger = logging.getLogger(__name__)

UNREACHABLE_AFTER = 5  # Failed readings in a row
UNREACHABLE_READ_INTERVAL = 30 * 60  # Seconds
UNREACHABLE_REMINDER_INTERVAL = 24 * 3600  # Seconds


class Availability:
    """Availability of a device, which limits the reads and log messages if it's unreachable.

    A device is unreachable after UNREACHABLE_AFTER failed readings in a row,
    e.g. with an empty battery. It's then read only every
    UNREACHABLE_READ_INTERVAL seconds. Its failures are logged as debug
    messages, with a daily reminder.
    """

    def __init__(self, name: str):
        self.name = name
        self.failures = 0
        self._since = 0.0  # Time of the first failure
        self._next_read = 0.0
        self._reminded = 0.0

    @property
    def unreachable(self) -> bool:
        """Whether the device is unreachable."""
        return self.failures >= UNREACHABLE_AFTER

    def due(self, now: float) -> bool:
        """Return whether the device is to be read."""
        return not self.unreachable or now >= self._next_read

    def failed(self, error: DeviceError, now: float) -> None:
        """Register and log a failed reading."""
        if self.failures == 0:
            self._since = now
        self.failures += 1
        if self.failures < UNREACHABLE_AFTER:
            logger.error("%s", error)
        elif self.failures == UNREACHABLE_AFTER:
            logger.error("%s", error)
            logger.warning("Device %s unreachable since %s: read every %d min, failures logged "
                           "as debug messages", self.name, _local_time(self._since),
                           UNREACHABLE_READ_INTERVAL // 60)
            self._reminded = now
        else:
            logger.debug("%s", error)
            if now - self._reminded >= UNREACHABLE_REMINDER_INTERVAL:
                logger.warning("Device %s still unreachable since %s", self.name,
                               _local_time(self._since))
                self._reminded = now
        if self.unreachable:
            self._next_read = now + UNREACHABLE_READ_INTERVAL

    def succeeded(self, now: float) -> None:
        """Register a successful reading."""
        if self.unreachable:
            # Same level as the message of the unreachable device
            logger.warning("Device %s reachable again after %s", self.name,
                           _duration(now - self._since))
        self.failures = 0


def _local_time(timestamp: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(timestamp))


def _duration(seconds: float) -> str:
    days, minutes = divmod(round(seconds / 60), 24 * 60)
    hours, minutes = divmod(minutes, 60)
    parts = [f"{days} d" if days else "", f"{hours} h" if hours else "",
             f"{minutes} min" if minutes or not (days or hours) else ""]
    return " ".join(part for part in parts if part)


class Bridge:
    """Airthings Bridge: devices, consumers and web server of a configuration."""

    def __init__(self, config: Config):
        self.config = config
        self.live = LiveState()
        self.sensor_log: SensorLog | None = None
        self.matter: MatterBridge | None = None
        self.web_server: WebServer | None = None
        self._consumers: list[Consumer] = []
        self._consumers_started = asyncio.Event()
        self._availability: dict[str, Availability] = {}
        self._stopping = asyncio.Event()

        self.devices: list[AirthingsDevice | EmulatedDevice] = []
        for device_config in config.devices:
            device = create_device(device_config.serial, device_config.name)
            self.devices.append(EmulatedDevice(type(device), device.serial, device.name)
                                if config.emulation else device)
            self._availability[device.name] = Availability(device.name)

    @staticmethod
    def model(device: AirthingsDevice | EmulatedDevice) -> type[AirthingsDevice]:
        """Return the model (device class) of a device."""
        return device.model if isinstance(device, EmulatedDevice) else type(device)

    def meta(self) -> dict[str, Any]:
        """Return the measurements and the devices (/meta format).

        'logged' lists the keys logged into the CSV file, if there is one.
        """
        logging_enabled = self.sensor_log is not None
        return {
            "measurements": [dataclasses.asdict(m) for m in MEASUREMENTS],
            "devices": [{"name": d.name, "serial": d.serial,
                         "model": self.model(d).PRODUCT_NAME,
                         "values": list(self.model(d).value_keys()),
                         "logged": list(self.model(d).SENSOR_KEYS) if logging_enabled else []}
                        for d in self.devices],
        }

    def stop(self) -> None:
        """Request the bridge to stop."""
        self._stopping.set()

    async def run(self) -> None:
        """Run the bridge until stop() is called or SIGINT/SIGTERM is received.

        Raises BridgeError or OSError if a consumer or the web server can't be
        started.
        """
        self._handle_signals()
        poll = stopping = None
        try:
            await self._start()
            # The devices are read while the consumers start (the Matter
            # process takes a while on a Raspberry Pi)
            logger.info("Start polling the devices")
            poll = asyncio.create_task(self._poll())
            await self._start_consumers()
            stopping = asyncio.create_task(self._stopping.wait())
            await asyncio.wait({poll, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if poll.done():
                poll.result()  # Raise the exception that ended the polling
        finally:
            for task in (poll, stopping):
                if task is not None and not task.done():
                    task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
            await self._stop()
        logger.info("Airthings Bridge ended")

    def _handle_signals(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            # Not supported on Windows, where Ctrl+C cancels the main task
            with contextlib.suppress(NotImplementedError, RuntimeError):
                loop.add_signal_handler(sig, self.stop)

    async def _start(self) -> None:
        config = self.config
        if config.file is not None:
            logger.info("Configuration file: %s", config.file)
        if config.emulation:
            logger.warning("Emulated devices")

        # The consumers are imported on use, to load their libraries only if needed
        if config.csv is not None:
            from airthings_bridge.consumers.sensorlog import SensorLog
            logger.info("Open the CSV data log file '%s'", config.csv)
            start = time.perf_counter()
            self.sensor_log = SensorLog(
                config.csv, {d.name: list(self.model(d).SENSOR_KEYS) for d in self.devices},
                retention=config.data_retention)
            logger.info("  %d records read in %.1f s", len(self.sensor_log),
                        time.perf_counter() - start)
            self._consumers.append(self.sensor_log)
        if config.alerts:
            from airthings_bridge.consumers.alerts import Alerts
            self._consumers.append(Alerts(config.alerts, config.smtp))
        if config.mqtt is not None:
            from airthings_bridge.consumers.mqtt import MqttPublisher
            self._consumers.append(MqttPublisher(config.mqtt))
        if config.matter is not None:
            from airthings_bridge.consumers.matter import MatterBridge
            self.matter = MatterBridge(
                config.matter, [(d.serial, d.name, self.model(d)) for d in self.devices])
            self._consumers.append(self.matter)

        if config.port is not None:
            if config.developer:
                logger.warning("Developer mode is enabled: The /eval HTTP request "
                               "evaluates any provided Python expression!")
            self.web_server = WebServer(
                config.port, self.live, self.meta(), self.sensor_log,
                list(config.graph_decimations), config.developer, {"bridge": self},
                self.matter.status if self.matter is not None else None,
                self.matter.open_pairing if self.matter is not None else None)
            await self.web_server.start()
            logger.info("HTTP/Web server listening on port %s", self.web_server.port)

    async def _start_consumers(self) -> None:
        started = []
        try:
            for consumer in self._consumers:
                await consumer.start()
                started.append(consumer)
        finally:
            self._consumers = started
        self._consumers_started.set()

    async def _stop(self) -> None:
        if self.web_server is not None:
            await self.web_server.stop()
        for consumer in reversed(self._consumers):
            try:
                await consumer.stop()
            except Exception as err:
                logger.error("Failed to stop %s: %s", type(consumer).__name__, err)
        self._consumers = []

    async def _poll(self) -> None:
        config = self.config
        cycle_time = time.time()
        if config.emulation and self.sensor_log is not None and len(self.sensor_log) == 0:
            # Pre-fill the empty log by starting in the past (the logged data
            # has to be in chronological order)
            cycle_time -= config.data_retention
        while True:
            readings = []
            for device in self.devices:
                reading = await self._read(device)
                # Shown before the other devices are read
                self.live.update(reading)
                readings.append(reading)
            cycle = Cycle(cycle_time, tuple(readings))
            await self._consumers_started.wait()
            for consumer in self._consumers:
                try:
                    await consumer.handle(cycle)
                except Exception as err:
                    logger.error("%s failed: %s", type(consumer).__name__, err)
                    logger.debug("Stack trace:", exc_info=True)
            cycle_time += config.period
            await asyncio.sleep(max(0.0, cycle_time - time.time()))

    async def _read(self, device: AirthingsDevice | EmulatedDevice) -> Reading:
        # Devices are read one after the other, BLE adapters handle a single
        # connection best
        availability = self._availability[device.name]
        if not availability.due(time.time()):
            return Reading(device.name, {})
        logger.debug("Reading sensor data for device %s", device.name)
        try:
            values = await device.read(self.config.retries, self.config.retry_delay,
                                       quiet=availability.unreachable)
        except DeviceError as err:
            availability.failed(err, time.time())
            return Reading(device.name, {})
        availability.succeeded(time.time())
        logger.debug("  -> %s", values)
        return Reading(device.name, values, time.time())
