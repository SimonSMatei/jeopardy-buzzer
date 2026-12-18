"""Tests for state.json saving and the hub saving after every change."""

import pytest
from fastapi.testclient import TestClient

from src.server.game import Game
from src.server.hub import Hub
from src.server.main import app
from src.server.storage import load_state, save_state, set_aside

from .test_game import make_questions


def test_save_then_load(tmp_path):
    path = tmp_path / "state.json"
    assert load_state(path) is None  # nothing saved yet
    save_state({"a": 1}, path)
    save_state({"a": 2}, path)
    assert load_state(path) == {"a": 2}
    assert not (tmp_path / "state.tmp").exists()  # the temporary file was swapped in


def test_an_unreadable_save_is_kept_aside(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{ half a file", encoding="utf-8")
    with pytest.raises(ValueError):
        load_state(path)
    kept = set_aside(path)
    assert kept.name == "state.old.json" and kept.exists() and not path.exists()


def test_every_change_is_saved():
    saves = []
    app.state.hub = Hub(Game(make_questions()), "1234", save=saves.append)
    with TestClient(app) as client, client.websocket_connect("/ws") as host:
        host.send_json({"type": "hello", "role": "host", "pin": "1234"})
        host.send_json({"type": "setup", "team_count": 4})
        while not saves:
            host.receive_json()
    assert saves[-1]["state"]["phase"] == "board"
    assert len(saves[-1]["state"]["teams"]) == 4


def test_a_failed_save_does_not_stop_the_game(capsys):
    def broken_disk(_data):
        raise OSError("disk full")
    hub = Hub(Game(make_questions()), "1234", save=broken_disk)
    hub._save()
    assert "couldn't save" in capsys.readouterr().out
