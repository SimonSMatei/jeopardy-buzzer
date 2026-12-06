"""Tests for the app setup in main.py."""

from src.server.main import _ignore_dropped_connections


class FakeLoop:
    """Records what would have been printed by asyncio's default error handler."""

    def __init__(self):
        self.printed = []

    def default_exception_handler(self, context):
        self.printed.append(context)


def test_dropped_connection_error_is_hidden():
    loop = FakeLoop()
    _ignore_dropped_connections(loop, {"exception": ConnectionResetError(10054, "reset")})
    assert loop.printed == []


def test_other_errors_are_still_shown():
    loop = FakeLoop()
    context = {"exception": ValueError("a real bug")}
    _ignore_dropped_connections(loop, context)
    assert loop.printed == [context]


def test_errors_without_an_exception_are_still_shown():
    loop = FakeLoop()
    _ignore_dropped_connections(loop, {"message": "something odd"})
    assert len(loop.printed) == 1
