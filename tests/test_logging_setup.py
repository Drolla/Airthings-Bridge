"""Tests for the logging configuration."""

import logging.config

import pytest

from airthings_bridge.logging_setup import configure_logging, set_log_level


def test_log_file_survives_restarts(monkeypatch):
    configs = []
    monkeypatch.setattr(logging.config, "dictConfig", configs.append)
    configure_logging("bridge.log")
    assert configs[0]["handlers"]["default"]["mode"] == "a"


@pytest.mark.parametrize(("log", "discovery", "shown"), [
    ("", True, True), (None, True, True), ("bridge.log", True, False), (None, False, False)])
def test_device_discovery_on_console(monkeypatch, log, discovery, shown):
    configs = []
    monkeypatch.setattr(logging.config, "dictConfig", configs.append)
    configure_logging(log, discovery=discovery)
    assert ("airthings_bridge.airthings.common" in configs[0]["loggers"]) is shown


@pytest.fixture
def restore_levels():
    loggers = [logging.getLogger(name) for name in
               ("airthings_bridge", "airthings_bridge.bridge", "airthings_bridge.mail")]
    levels = [logger.level for logger in loggers]
    yield loggers
    for logger, level in zip(loggers, levels, strict=True):
        logger.setLevel(level)


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "ERROR"])
def test_log_level_overrides_all_bridge_loggers(restore_levels, level):
    package, bridge, mail = restore_levels
    package.setLevel(logging.WARNING)
    bridge.setLevel(logging.INFO)
    set_log_level(level)
    assert {logger.getEffectiveLevel() for logger in (package, bridge, mail)} == {
        logging.getLevelName(level)}
