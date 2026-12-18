"""Tests for config.json."""

import json

import pytest

from src.server.config import Config, ConfigError, load_config, parse_config


def test_no_file_means_defaults(tmp_path):
    assert load_config(tmp_path / "config.json") == Config()


def test_the_example_file_is_valid():
    config = load_config(__import__("pathlib").Path("config.example.json"))
    assert config == Config()  # the example lists the defaults


def test_settings_are_used():
    config = parse_config({"pin": "2412", "theme": "classic", "remote_mode": "hold",
                           "sounds": False, "answer_seconds": 8, "_comment": "hi"})
    assert config.pin == "2412" and config.theme == "classic"
    assert config.remote_mode == "hold" and config.sounds is False
    settings = config.game_settings()
    assert settings.answer_seconds == 8.0 and settings.deduct_on_wrong is True


def test_every_problem_is_reported_at_once():
    with pytest.raises(ConfigError) as e:
        parse_config({"pin": 2412, "thme": "classic", "sounds": "yes",
                      "answer_seconds": 0})
    message = str(e.value)
    assert '"pin"' in message and 'Unknown setting "thme"' in message
    assert '"sounds"' in message and '"answer_seconds"' in message


def test_broken_json_is_explained(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"pin": "1234",}', encoding="utf-8")
    with pytest.raises(ConfigError, match="isn't valid JSON"):
        load_config(path)


def test_a_bad_pin_is_refused():
    for pin in ["12", "abcd", "123456789"]:
        with pytest.raises(ConfigError):
            parse_config({"pin": pin})
    assert parse_config({"pin": None}).pin is None
