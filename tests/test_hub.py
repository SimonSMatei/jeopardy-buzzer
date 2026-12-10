"""Tests for the WebSocket hub: real connections to the app, no browser needed."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.server.game import Game
from src.server.hub import CLOSE_WRONG_PIN, Hub
from src.server.main import app

from .test_game import make_questions

PIN = "1234"


@pytest.fixture
def client():
    app.state.hub = Hub(Game(make_questions()), PIN)
    return TestClient(app)


def connect(client, **hello):
    """Open a connection, say hello, and skip past the welcome + first state."""
    ws = client.websocket_connect("/ws").__enter__()
    ws.send_json({"type": "hello", **hello})
    assert ws.receive_json()["type"] == "welcome"
    assert ws.receive_json()["type"] == "state"
    return ws


def next_of_type(ws, kind):
    """Read messages until one of the given type arrives."""
    while True:
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg


def state_where(ws, check):
    """Read state updates until one passes check(state); earlier ones are skipped."""
    while True:
        state = next_of_type(ws, "state")["state"]
        if check(state):
            return state


def start_game_and_open_clue(host):
    host.send_json({"type": "setup", "team_count": 5})
    next_of_type(host, "state")
    host.send_json({"type": "select_clue", "category": 0, "row": 0})
    next_of_type(host, "state")
    host.send_json({"type": "open_buzzing"})
    return next_of_type(host, "state")["state"]


def test_board_connects_and_gets_state(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "board"})
        assert ws.receive_json() == {"type": "welcome", "role": "board", "team": None,
                                     "theme": "classic", "remote_mode": "tap"}
        state = ws.receive_json()
        assert state["type"] == "state"
        assert state["state"]["phase"] == "setup"


def test_wrong_pin_is_refused(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "hello", "role": "host", "pin": "0000"})
        assert ws.receive_json() == {"type": "error", "message": "Wrong PIN."}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == CLOSE_WRONG_PIN


def test_first_message_must_be_hello(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "correct"})
        assert ws.receive_json()["type"] == "error"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_team_cannot_do_host_actions(client):
    team = connect(client, role="team", team=1)
    team.send_json({"type": "setup", "team_count": 5})
    assert team.receive_json() == {"type": "error", "message": "Only the host can do that."}


def test_host_action_reaches_every_page(client):
    host = connect(client, role="host", pin=PIN)
    board = connect(client, role="board")
    host.send_json({"type": "setup", "team_count": 4})
    assert len(next_of_type(board, "state")["state"]["teams"]) == 4


def test_game_errors_go_back_to_the_host(client):
    host = connect(client, role="host", pin=PIN)
    host.send_json({"type": "correct"})  # nobody has buzzed (we're still in setup)
    assert next_of_type(host, "error")["message"] == "No team is answering right now."


def test_phone_buzz_wins_and_everyone_sees_it(client):
    host = connect(client, role="host", pin=PIN)
    board = connect(client, role="board")
    phone = connect(client, role="team", team=3)
    start_game_and_open_clue(host)

    phone.send_json({"type": "buzz"})
    assert next_of_type(phone, "buzz_result")["result"] == "accepted"
    assert state_where(board, lambda s: s["phase"] == "answering")["buzzed_team"] == 3
    assert state_where(host, lambda s: s["phase"] == "answering")["buzzed_team"] == 3


def test_phone_cannot_buzz_for_another_team(client):
    host = connect(client, role="host", pin=PIN)
    phone = connect(client, role="team", team=3)
    start_game_and_open_clue(host)

    phone.send_json({"type": "buzz", "team": 1})  # trying to buzz as team 1
    result = next_of_type(phone, "buzz_result")
    assert result["team"] == 3  # ignored the "team": 1; buzzed as itself


def test_early_press_tells_the_phone_how_long_to_wait(client):
    host = connect(client, role="host", pin=PIN)
    phone = connect(client, role="team", team=3)
    host.send_json({"type": "setup", "team_count": 5})
    host.send_json({"type": "select_clue", "category": 0, "row": 0})
    state_where(phone, lambda s: s["phase"] == "clue")
    phone.send_json({"type": "buzz"})
    result = next_of_type(phone, "buzz_result")
    assert result["result"] == "not_open"
    assert 0 < result["penalty_left"] <= 0.5


def test_keyboard_buzz_from_host_page(client):
    host = connect(client, role="host", pin=PIN)
    start_game_and_open_clue(host)
    host.send_json({"type": "buzz", "team": 2})
    assert next_of_type(host, "buzz_result") == {
        "type": "buzz_result", "team": 2, "result": "accepted", "penalty_left": 0}


def test_only_the_host_gets_the_answer(client):
    host = connect(client, role="host", pin=PIN)
    board = connect(client, role="board")
    phone = connect(client, role="team", team=1)
    host_state = start_game_and_open_clue(host)
    assert host_state["clue"]["answer"] == "SECRET-ANSWER-0-100"

    # The board and phone each got 3 updates: setup, select_clue, open_buzzing.
    for page in (board, phone):
        for _ in range(3):
            assert "SECRET-ANSWER" not in str(next_of_type(page, "state"))


def test_garbage_messages_do_not_crash_the_server(client):
    board = connect(client, role="board")
    board.send_text("this is not json")
    assert board.receive_json()["type"] == "error"
    board.send_json({"type": "buzz", "team": "two"})
    assert board.receive_json()["type"] == "error"


@pytest.mark.parametrize("path", ["/", "/board", "/host", "/remote", "/buzz?team=1", "/dev"])
def test_every_page_loads(client, path):
    assert client.get(path).status_code == 200
