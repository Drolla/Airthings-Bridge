"""End-to-end tests: the bridge with emulated devices and its HTTP interface."""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time

import aiohttp
import pytest

from airthings_bridge.bridge import Bridge
from airthings_bridge.config import build_config

DEVICES = ["2930123456, office", "3250123456, cellar"]


def _config(tmp_path, **changes):
    data = {"sn": DEVICES, "emulation": True, "port": 0, "csv": str(tmp_path / "log.csv"),
            "period": 60, "data_retention": 3600}
    data.update(changes)
    return build_config(data)


async def _with_bridge(config, check):
    """Run the bridge, call check(get) when it serves data, and stop it."""
    bridge = Bridge(config)
    task = asyncio.create_task(bridge.run())
    async with aiohttp.ClientSession() as session:
        async def get(path):
            url = f"http://127.0.0.1:{bridge.web_server.port}{path}"
            async with session.get(url) as response:
                return response.status, await response.text()

        for _ in range(100):
            await asyncio.sleep(0.05)
            if bridge.web_server is not None and bridge.live.as_json()["devices"]:
                break
        try:
            await check(get)
        finally:
            bridge.stop()
            await task
    assert [t for t in asyncio.all_tasks() if t is not asyncio.current_task()] == []


def test_http_requests(tmp_path):
    async def check(get):
        status, body = await get("/")
        assert status == 200 and "<title>Airthings Bridge</title>" in body

        status, body = await get("/data")
        devices = json.loads(body)["devices"]
        assert set(devices) == {"office", "cellar"}
        assert {"co2", "radon_st", "update_time"} <= set(devices["office"])
        assert {"radon_week", "radon_year"} <= set(devices["cellar"])

        status, body = await get("/meta")
        meta = json.loads(body)
        assert meta["devices"][1] == {
            "name": "cellar", "serial": "3250123456", "model": "Corentium Home 2",
            "values": ["radon_st", "radon_week", "radon_month", "radon_lt", "temperature",
                       "humidity", "radon_year", "battery"],
            "logged": ["radon_st", "radon_week", "radon_month", "radon_lt", "temperature",
                       "humidity"]}
        assert meta["measurements"][0] == {
            "key": "radon_st", "label": "Radon, 1 day average", "unit": "Bq/m³"}

        status, body = await get("/csv?*:temperature;*:radon_lt")
        lines = body.splitlines()
        assert lines[0] == ("Time,office:temperature,cellar:temperature,"
                            "office:radon_lt,cellar:radon_lt")
        assert len(lines) > 50  # Emulation pre-fills an empty log

        status, body = await get("/csv?re=cellar:radon_.*")
        assert body.splitlines()[0] == ("Time,cellar:radon_st,cellar:radon_week,"
                                        "cellar:radon_month,cellar:radon_lt")
        assert (await get("/csv?re=("))[0] == 400
        assert (await get("/matter"))[0] == 404  # Matter not configured

        assert (await get("/ui/dygraph.min.js"))[0] == 200
        assert (await get("/ui/../server.py"))[0] == 404
        assert (await get("/ui/..%2Fserver.py"))[0] == 404
        assert (await get("/eval?1+1"))[0] == 404

    asyncio.run(_with_bridge(_config(tmp_path), check))


def test_developer_mode(tmp_path):
    async def check(get):
        assert await get("/eval?1+1") == (200, "Result:<br>2")
        assert await get("/eval?len(bridge.devices)") == (200, "Result:<br>2")
        assert (await get("/eval?1/0"))[1].startswith("Error:")

    asyncio.run(_with_bridge(_config(tmp_path, developer=True), check))


def test_without_csv_log(tmp_path):
    async def check(get):
        assert (await get("/csv"))[0] == 404
        meta = json.loads((await get("/meta"))[1])
        assert all(device["logged"] == [] for device in meta["devices"])

    asyncio.run(_with_bridge(_config(tmp_path, csv=None), check))


def test_restart_reloads_the_log(tmp_path):
    async def check(get):
        pass

    asyncio.run(_with_bridge(_config(tmp_path), check))
    records = (tmp_path / "log.csv").read_text().count("\n")

    async def check_reload(get):
        lines = (await get("/csv?*:co2"))[1].splitlines()
        assert len(lines) >= 50

    asyncio.run(_with_bridge(_config(tmp_path), check_reload))
    assert (tmp_path / "log.csv").read_text().count("\n") > records


def test_web_ui_available_while_the_consumers_start(tmp_path, monkeypatch):
    from airthings_bridge.consumers.sensorlog import SensorLog

    async def run():
        release = asyncio.Event()
        started = []

        async def slow_start(self):
            await release.wait()
            started.append(self)

        monkeypatch.setattr(SensorLog, "start", slow_start)
        bridge = Bridge(_config(tmp_path))
        task = asyncio.create_task(bridge.run())
        try:
            for _ in range(100):
                await asyncio.sleep(0.01)
                if bridge.web_server is not None and bridge.web_server.port != 0:
                    break
            url = f"http://127.0.0.1:{bridge.web_server.port}/meta"
            async with aiohttp.ClientSession() as session, session.get(url) as response:
                return response.status, list(started)
        finally:
            release.set()
            bridge.stop()
            await task

    assert asyncio.run(run()) == (200, [])


def test_devices_read_while_the_consumers_start(tmp_path, monkeypatch):
    from airthings_bridge.consumers.sensorlog import SensorLog
    from airthings_bridge.emulation import EmulatedDevice

    handled = []

    async def run():
        release = asyncio.Event()
        start, handle = SensorLog.start, SensorLog.handle

        async def slow_start(self):
            await release.wait()
            await start(self)

        async def recorded_handle(self, cycle):
            handled.append(cycle)
            await handle(self, cycle)

        monkeypatch.setattr(SensorLog, "start", slow_start)
        monkeypatch.setattr(SensorLog, "handle", recorded_handle)
        # Emulated devices without emulation mode, which would pre-fill the log
        bridge = Bridge(_config(tmp_path, emulation=False))
        bridge.devices = [EmulatedDevice(type(d), d.serial, d.name) for d in bridge.devices]
        task = asyncio.create_task(bridge.run())
        try:
            for _ in range(100):
                await asyncio.sleep(0.01)
                if len(bridge.live.as_json()["devices"]) == 2:
                    break
            read_before_start = list(bridge.live.as_json()["devices"])
            await asyncio.sleep(0.05)
            handled_before_start = len(handled)
            release.set()
            for _ in range(100):
                await asyncio.sleep(0.01)
                if handled:
                    break
            return read_before_start, handled_before_start
        finally:
            release.set()
            bridge.stop()
            await task

    assert asyncio.run(run()) == (["office", "cellar"], 0)
    assert len(handled) == 1
    assert [reading.device for reading in handled[0].readings] == ["office", "cellar"]


def test_consumer_start_error_stops_the_polling(tmp_path, monkeypatch):
    from airthings_bridge.consumers.sensorlog import SensorLog
    from airthings_bridge.errors import BridgeError

    async def failing_start(self):
        await asyncio.sleep(0.05)
        raise BridgeError("start failed")

    monkeypatch.setattr(SensorLog, "start", failing_start)

    async def run():
        with pytest.raises(BridgeError, match="start failed"):
            await Bridge(_config(tmp_path)).run()
        assert [t for t in asyncio.all_tasks() if t is not asyncio.current_task()] == []

    asyncio.run(run())


def test_devices_shown_before_the_cycle_ends(tmp_path, monkeypatch):
    from airthings_bridge.emulation import EmulatedDevice

    read = EmulatedDevice.read

    async def run():
        release = asyncio.Event()

        async def slow_read(self, *args, **kwargs):
            if self.name == "cellar":
                await release.wait()
            return await read(self, *args, **kwargs)

        monkeypatch.setattr(EmulatedDevice, "read", slow_read)
        bridge = Bridge(_config(tmp_path, csv=None))
        task = asyncio.create_task(bridge.run())
        try:
            for _ in range(100):
                await asyncio.sleep(0.01)
                if bridge.live.as_json()["devices"]:
                    break
            await asyncio.sleep(0.05)
            return list(bridge.live.as_json()["devices"])
        finally:
            release.set()
            bridge.stop()
            await task

    assert asyncio.run(run()) == ["office"]


def test_port_in_use(tmp_path):
    async def run():
        server = await asyncio.start_server(lambda r, w: None, port=0)
        port = server.sockets[0].getsockname()[1]
        try:
            with pytest.raises(OSError):
                await Bridge(_config(tmp_path, port=port, csv=None)).run()
        finally:
            server.close()

    asyncio.run(run())


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM requires POSIX")
def test_sigterm_stops_the_bridge(tmp_path):
    log = tmp_path / "bridge.log"
    process = subprocess.Popen(
        [sys.executable, "-m", "airthings_bridge", *DEVICES, "--emulation", "--port", "0",
         "--csv", str(tmp_path / "log.csv"), "--log", str(log)])
    try:
        for _ in range(100):
            time.sleep(0.1)
            if log.exists() and "Start polling" in log.read_text():
                break
        os.kill(process.pid, signal.SIGTERM)
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()
    assert "Airthings Bridge ended" in log.read_text()


def test_consumer_libraries_loaded_on_use(tmp_path):
    # In a new interpreter, as the other tests import the libraries
    script = f"""
import asyncio, sys
from airthings_bridge import cli
from airthings_bridge.bridge import Bridge
from airthings_bridge.config import build_config

async def run():
    bridge = Bridge(build_config({{"sn": {DEVICES!r}, "emulation": True, "port": 0,
                                   "csv": {str(tmp_path / "log.csv")!r}}}))
    asyncio.get_running_loop().call_later(1, bridge.stop)
    await bridge.run()

asyncio.run(run())
print(sorted({{"aiomqtt", "aiosmtplib"}} & set(sys.modules)))
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "[]"
