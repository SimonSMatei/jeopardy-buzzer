import datetime

from src.server.theme import pick_theme


def test_december_is_christmas():
    assert pick_theme(today=datetime.date(2026, 12, 1)) == "christmas"
    assert pick_theme(today=datetime.date(2026, 12, 31)) == "christmas"


def test_other_months_are_classic():
    assert pick_theme(today=datetime.date(2026, 11, 30)) == "classic"
    assert pick_theme(today=datetime.date(2027, 1, 1)) == "classic"


def test_a_theme_can_be_forced():
    assert pick_theme("classic", today=datetime.date(2026, 12, 19)) == "classic"
    assert pick_theme("christmas", today=datetime.date(2026, 7, 4)) == "christmas"
