"""Tests for the bridge: availability of the devices."""

import asyncio
import logging
import time

import pytest

from airthings_bridge import bridge as bridge_module
from airthings_bridge.bridge import Availability, Bridge, _duration
from airthings_bridge.config import build_config
from airthings_bridge.errors import DeviceError

MINUTE = 60
DAY = 24 * 3600
ERROR = DeviceError("Failed to communicate with device 2930123456/office")


def _messages(caplog):
    """Return the error and warning messages logged since the last call."""
    messages = [(r.levelname, r.getMessage()) for r in caplog.records
                if r.levelno >= logging.WARNING]
    caplog.clear()
    return messages


@pytest.mark.parametrize("seconds, text", [
    (10, "0 min"), (35 * MINUTE, "35 min"), (2 * 3600, "2 h"), (134 * MINUTE, "2 h 14 min"),
    (DAY + 2 * 3600, "1 d 2 h")])
def test_duration(seconds, text):
    assert _duration(seconds) == text


def test_availability(caplog):
    caplog.set_level(logging.DEBUG, logger=bridge_module.logger.name)
    availability = Availability("office")
    now = 1000.0
    # Short failures are logged as errors
    for _ in range(4):
        availability.failed(ERROR, now)
        now += 2 * MINUTE
    assert _messages(caplog) == [("ERROR", str(ERROR))] * 4
    assert availability.due(now) and not availability.unreachable

    availability.failed(ERROR, now)
    assert availability.unreachable
    assert _messages(caplog) == [
        ("ERROR", str(ERROR)),
        ("WARNING", f"Device office unreachable since {bridge_module._local_time(1000.0)}: "
                    "read every 30 min, failures logged as debug messages")]

    # Read every 30 min, failures as debug messages, a daily reminder
    assert not availability.due(now + 29 * MINUTE)
    reminders = []
    while now < 1000.0 + DAY + 3600:
        now += 30 * MINUTE
        assert availability.due(now)
        availability.failed(ERROR, now)
        reminders += _messages(caplog)
    assert reminders == [
        ("WARNING", f"Device office still unreachable since {bridge_module._local_time(1000.0)}")]

    availability.succeeded(1000.0 + DAY + 2 * 3600)
    assert _messages(caplog) == [("WARNING", "Device office reachable again after 1 d 2 h")]
    assert not availability.unreachable and availability.due(now)


def test_recovery_of_a_short_failure_is_not_logged(caplog):
    availability = Availability("office")
    availability.failed(ERROR, 1000.0)
    caplog.clear()
    availability.succeeded(1120.0)
    assert caplog.records == []


def test_reading_of_an_unreachable_device(monkeypatch):
    bridge = Bridge(build_config({"sn": ["2930123456, office"], "emulation": True,
                                  "retries": 3}))
    device = bridge.devices[0]
    calls = []
    reachable = False

    async def read(retries, retry_delay, quiet=False):
        calls.append((retries, quiet))
        if not reachable:
            raise ERROR
        return {"temperature": 21.0}

    now = 1000.0
    monkeypatch.setattr(device, "read", read)
    monkeypatch.setattr(time, "time", lambda: now)

    async def cycle():
        return await bridge._read(device)

    for _ in range(5):
        assert asyncio.run(cycle()).values == {}
        now += 2 * MINUTE
    assert calls == [(3, False)] * 5

    # Not read until 30 min after the last failure
    calls.clear()
    assert asyncio.run(cycle()).values == {}
    assert calls == []
    now += 30 * MINUTE
    asyncio.run(cycle())
    assert calls == [(3, True)]

    # Back to normal reading
    reachable = True
    now += 30 * MINUTE
    assert asyncio.run(cycle()).values == {"temperature": 21.0}
    calls.clear()
    asyncio.run(cycle())
    assert calls == [(3, False)]
