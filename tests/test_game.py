"""Tests for the game rules. Run them with:  .venv/Scripts/python -m pytest"""

import json

import pytest

from src.server.game import BuzzResult, Game, GameError, GameSettings, Phase
from src.server.questions import Category, Clue, QuestionSet

VALUES = [100, 200, 300, 400, 500]


class FakeClock:
    """A clock the tests control, so penalty/timer tests don't have to really wait."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_questions() -> QuestionSet:
    categories = tuple(
        Category(
            name=f"Category {c}",
            clues=tuple(
                Clue(value=v, clue=f"Clue {c}-{v}", answer=f"SECRET-ANSWER-{c}-{v}",
                     seconds=20 if (c, v) == (0, 500) else None)
                for v in VALUES
            ),
        )
        for c in range(5)
    )
    return QuestionSet(title="Test", categories=categories, final=None)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def game(clock):
    """A 5-team game, already set up and on the board."""
    g = Game(make_questions(), GameSettings(), clock=clock)
    g.setup(5)
    return g


def open_clue(game, category=0, row=0):
    """Pick a clue and open buzzing: the usual start of every round."""
    game.select_clue(category, row)
    game.open_buzzing()


# ----------------------------------------------------------------------------
# Setup
# ----------------------------------------------------------------------------

def test_default_teams_use_color_names():
    g = Game(make_questions())
    g.setup(5)
    names = [t["name"] for t in g.state_for_board()["teams"]]
    assert names == ["Blue", "Red", "Yellow", "Green", "Purple"]


@pytest.mark.parametrize("count", [4, 6])
def test_four_to_six_teams_allowed(count):
    g = Game(make_questions())
    g.setup(count)
    assert len(g.state_for_board()["teams"]) == count


@pytest.mark.parametrize("count", [3, 7])
def test_other_team_counts_rejected(count):
    with pytest.raises(GameError):
        Game(make_questions()).setup(count)


def test_custom_names_and_blank_names_fall_back_to_color():
    g = Game(make_questions())
    g.setup(4, ["Shepherds", "  ", "Wise Men"])
    names = [t["name"] for t in g.state_for_board()["teams"]]
    assert names == ["Shepherds", "Red", "Wise Men", "Green"]


def test_reset_keeps_names_but_clears_scores(game):
    open_clue(game)
    game.buzz(1)
    game.correct()
    game.reset()
    assert game.phase == Phase.SETUP
    assert game.score(1) == 0
    assert not game.can_undo


# ----------------------------------------------------------------------------
# Who buzzed first
# ----------------------------------------------------------------------------

def test_first_buzz_wins_and_the_rest_are_too_late(game):
    open_clue(game)
    assert game.buzz(3) == BuzzResult.ACCEPTED
    assert game.buzz(1) == BuzzResult.TOO_LATE  # arrived right after: still too late
    assert game.buzz(3) == BuzzResult.TOO_LATE  # pressing again changes nothing
    assert game.state_for_board()["buzzed_team"] == 3


def test_buzz_before_open_is_ignored(game):
    game.select_clue(0, 0)
    assert game.buzz(2) == BuzzResult.NOT_OPEN
    assert game.phase == Phase.CLUE


def test_buzz_on_the_board_is_ignored(game):
    assert game.buzz(2) == BuzzResult.NOT_OPEN


def test_unknown_team_is_ignored(game):
    open_clue(game)
    assert game.buzz(6) == BuzzResult.NO_SUCH_TEAM  # only 5 teams in this game
    assert game.phase == Phase.OPEN


# ----------------------------------------------------------------------------
# Correct / Wrong
# ----------------------------------------------------------------------------

def test_correct_adds_points_and_shows_the_answer(game):
    open_clue(game, 0, 2)  # 300
    game.buzz(1)
    game.correct()
    assert game.score(1) == 300
    assert game.phase == Phase.REVEALED
    state = game.state_for_board()
    assert state["clue"]["answer"] == "SECRET-ANSWER-0-300"
    assert state["result"] == {"team": 1, "points": 300}
    assert state["categories"][0]["used"][2] is True
    game.back_to_board()
    assert game.phase == Phase.BOARD
    assert game.state_for_board()["result"] is None


def test_next_clue_can_be_picked_straight_from_a_revealed_answer(game):
    open_clue(game, 0, 0)
    game.buzz(1)
    game.correct()
    game.select_clue(1, 0)  # no need to press Esc first
    assert game.phase == Phase.CLUE
    assert game.state_for_board()["result"] is None


def test_cannot_pick_another_clue_in_the_middle_of_one(game):
    open_clue(game, 0, 0)
    with pytest.raises(GameError):
        game.select_clue(1, 0)


def test_cannot_reveal_while_a_team_is_answering(game):
    open_clue(game)
    game.buzz(1)
    with pytest.raises(GameError):
        game.reveal_answer()


def test_used_clue_cannot_be_picked_again(game):
    open_clue(game)
    game.buzz(1)
    game.correct()
    with pytest.raises(GameError):
        game.select_clue(0, 0)


def test_wrong_deducts_locks_out_and_reopens(game):
    open_clue(game, 0, 1)  # 200
    game.buzz(1)
    game.wrong()
    assert game.score(1) == -200  # negative scores are allowed
    assert game.phase == Phase.OPEN
    assert game.buzz(1) == BuzzResult.ALREADY_WRONG
    assert game.buzz(2) == BuzzResult.ACCEPTED


def test_wrong_without_deduction(clock):
    g = Game(make_questions(), GameSettings(deduct_on_wrong=False), clock=clock)
    g.setup(5)
    open_clue(g)
    g.buzz(1)
    g.wrong()
    assert g.score(1) == 0


def test_everyone_wrong_closes_buzzing(game):
    open_clue(game)
    for team in range(1, 6):
        game.buzz(team)
        game.wrong()
    assert game.phase == Phase.CLUE
    with pytest.raises(GameError):
        game.open_buzzing()
    game.reveal_answer()
    assert game.phase == Phase.REVEALED


def test_correct_without_a_buzz_is_an_error(game):
    open_clue(game)
    with pytest.raises(GameError):
        game.correct()


# ----------------------------------------------------------------------------
# Early-buzz penalty
# ----------------------------------------------------------------------------

def test_pressing_just_before_buzzing_opens_costs_the_rest_of_the_penalty(game, clock):
    game.select_clue(0, 0)
    game.buzz(2)  # too early: locked out for 0.5 s from this press
    clock.advance(0.2)
    game.open_buzzing()
    assert game.buzz(2) == BuzzResult.PENALTY
    assert game.penalty_left(2) == pytest.approx(0.3)
    clock.advance(0.31)
    assert game.buzz(2) == BuzzResult.ACCEPTED


def test_an_accidental_press_long_before_opening_costs_nothing(game, clock):
    game.select_clue(0, 0)
    game.buzz(2)
    clock.advance(0.6)
    game.open_buzzing()
    assert game.buzz(2) == BuzzResult.ACCEPTED


def test_every_early_press_restarts_the_penalty(game, clock):
    game.select_clue(0, 0)
    for _ in range(5):  # mashing the button
        game.buzz(2)
        clock.advance(0.3)
    game.open_buzzing()
    assert game.penalty_left(2) == pytest.approx(0.2)
    assert game.buzz(2) == BuzzResult.PENALTY


def test_penalty_does_not_affect_teams_that_waited(game):
    game.select_clue(0, 0)
    game.buzz(2)
    game.open_buzzing()
    assert game.buzz(4) == BuzzResult.ACCEPTED


def test_penalty_can_be_turned_off(clock):
    g = Game(make_questions(), GameSettings(early_penalty_seconds=0), clock=clock)
    g.setup(5)
    g.select_clue(0, 0)
    g.buzz(2)
    g.open_buzzing()
    assert g.buzz(2) == BuzzResult.ACCEPTED


def test_pressing_while_another_team_answers_counts_as_early(game):
    open_clue(game)
    game.buzz(1)
    game.buzz(2)  # team 1 is answering; buzzing is closed
    game.wrong()  # reopens
    assert game.buzz(2) == BuzzResult.PENALTY
    assert game.buzz(3) == BuzzResult.ACCEPTED


def test_penalty_does_not_carry_over_to_the_next_clue(game):
    game.select_clue(0, 0)
    game.buzz(2)
    game.reveal_answer()
    game.back_to_board()
    open_clue(game, 1, 0)
    assert game.buzz(2) == BuzzResult.ACCEPTED


# ----------------------------------------------------------------------------
# No one got it / back to board
# ----------------------------------------------------------------------------

def test_reveal_shows_answer_and_uses_clue(game):
    open_clue(game)
    game.reveal_answer()
    state = game.state_for_board()
    assert state["clue"]["answer"] == "SECRET-ANSWER-0-100"
    assert state["categories"][0]["used"][0] is True
    game.back_to_board()
    assert game.phase == Phase.BOARD


def test_back_to_board_from_untouched_clue_keeps_it_playable(game):
    game.select_clue(0, 0)  # oops, wrong clue
    game.back_to_board()
    game.select_clue(0, 0)  # still allowed


def test_back_to_board_after_a_wrong_answer_uses_the_clue(game):
    open_clue(game)
    game.buzz(1)
    game.wrong()
    game.back_to_board()
    assert game.state_for_board()["categories"][0]["used"][0] is True


def test_cannot_leave_while_a_team_is_answering(game):
    open_clue(game)
    game.buzz(1)
    with pytest.raises(GameError):
        game.back_to_board()


# ----------------------------------------------------------------------------
# Undo and manual scores
# ----------------------------------------------------------------------------

def test_undo_correct_goes_back_to_the_same_team_answering(game):
    open_clue(game, 0, 2)
    game.buzz(4)
    game.correct()  # oops, meant Wrong
    game.undo()
    assert game.score(4) == 0
    assert game.phase == Phase.ANSWERING
    assert game.state_for_board()["buzzed_team"] == 4
    game.wrong()
    assert game.score(4) == -300


def test_undo_is_multi_level(game):
    open_clue(game, 0, 0)
    game.buzz(1)
    game.correct()  # +100
    open_clue(game, 1, 1)
    game.buzz(2)
    game.correct()  # +200
    game.undo()
    game.undo()
    assert game.score(1) == 0
    assert game.score(2) == 0
    assert game.state_for_board()["categories"][0]["used"][0] is False


def test_undo_with_nothing_to_undo_is_an_error(game):
    with pytest.raises(GameError):
        game.undo()


def test_undo_button_says_what_it_will_undo(game):
    assert game.undo_label is None
    open_clue(game, 0, 2)
    game.buzz(1)
    game.wrong()
    assert game.undo_label == "Wrong: Blue -300"
    game.buzz(2)
    game.correct()
    assert game.undo_label == "Correct: Red +300"
    game.adjust_score(3, -50)
    assert game.undo_label == "Score fix: Yellow -50"
    game.undo()
    assert game.undo_label == "Correct: Red +300"
    assert game.state_for_host()["undo_label"] == "Correct: Red +300"


def test_undo_label_for_reveal_and_wrong_without_deduction(clock):
    g = Game(make_questions(), GameSettings(deduct_on_wrong=False), clock=clock)
    g.setup(5)
    open_clue(g)
    g.buzz(1)
    g.wrong()
    assert g.undo_label == "Wrong: Blue"
    g.reveal_answer()
    assert g.undo_label == "Reveal answer"


def test_adjusting_by_zero_is_an_error(game):
    with pytest.raises(GameError):
        game.adjust_score(1, 0)


def test_manual_adjust_and_undo(game):
    game.adjust_score(3, 50)
    game.adjust_score(3, -500)
    assert game.score(3) == -450
    game.undo()
    assert game.score(3) == 50


# ----------------------------------------------------------------------------
# What each page can see
# ----------------------------------------------------------------------------

def test_board_never_sees_the_answer_before_reveal(game):
    game.select_clue(0, 0)
    assert "SECRET-ANSWER" not in json.dumps(game.state_for_board())
    game.open_buzzing()
    game.buzz(1)
    assert "SECRET-ANSWER" not in json.dumps(game.state_for_board())
    game.wrong()  # buzzing reopens for the others: the answer must stay hidden
    assert "SECRET-ANSWER" not in json.dumps(game.state_for_board())


def test_host_always_sees_the_answer(game):
    game.select_clue(0, 0)
    assert game.state_for_host()["clue"]["answer"] == "SECRET-ANSWER-0-100"


# ----------------------------------------------------------------------------
# Answer timer
# ----------------------------------------------------------------------------

def test_timer_waits_for_the_banner_flash_before_counting(game, clock):
    open_clue(game, 1, 0)
    game.buzz(1)
    clock.advance(1.0)  # still flashing (grace is 1.2 s)
    state = game.state_for_board()
    assert state["answer_seconds_left"] == game.settings.answer_seconds  # not counting yet
    assert state["answer_grace_left"] == 0.2


def test_timer_uses_default_seconds(game, clock):
    open_clue(game, 1, 0)
    game.buzz(1)
    clock.advance(1.2 + 3)  # flash, then 3 seconds of countdown
    state = game.state_for_board()
    total = game.settings.answer_seconds  # whatever the default is (6 s right now)
    assert state["answer_seconds"] == total
    assert state["answer_seconds_left"] == total - 3
    assert state["answer_grace_left"] == 0


def test_timer_uses_clue_seconds_when_given(game):
    open_clue(game, 0, 4)  # this clue has "seconds": 20
    game.buzz(1)
    assert game.state_for_board()["answer_seconds"] == 20


def test_timer_never_goes_below_zero(game, clock):
    open_clue(game)
    game.buzz(1)
    clock.advance(60)
    assert game.state_for_board()["answer_seconds_left"] == 0


# ----------------------------------------------------------------------------
# Saving and restoring (state.json)
# ----------------------------------------------------------------------------

def restarted(g, clock):
    """What run.py does after a restart: a new Game, restored from the saved data
    (sent through JSON, exactly like the real file)."""
    data = json.loads(json.dumps(g.snapshot()))
    fresh = Game(make_questions(), GameSettings(), clock=clock)
    fresh.restore(data)
    return fresh


def test_a_restart_carries_on_the_same_game(game, clock):
    game.select_clue(0, 1)
    game.open_buzzing()
    game.buzz(2)
    game.correct()  # Team 2 +200, answer showing
    game.adjust_score(3, -50)

    g = restarted(game, clock)
    assert g.state_for_host() == game.state_for_host()
    g.undo()  # the undo history survives too
    assert g.score(3) == 0
    g.undo()
    assert g.score(2) == 0 and g.phase == Phase.ANSWERING


def test_a_restart_mid_answer_restarts_their_timer(game, clock):
    game.select_clue(0, 0)
    game.open_buzzing()
    game.buzz(1)
    clock.advance(5)
    g = restarted(game, clock)
    assert g.phase == Phase.ANSWERING
    assert g.state_for_board()["answer_seconds_left"] == g.settings.answer_seconds


def test_a_save_from_a_different_board_is_refused(game, clock):
    data = game.snapshot()
    data["board_shape"] = [5, 5, 5]
    with pytest.raises(ValueError, match="changed shape"):
        Game(make_questions(), clock=clock).restore(data)


def test_a_damaged_save_is_refused(game, clock):
    data = game.snapshot()
    del data["state"]["teams"]
    with pytest.raises(ValueError, match="damaged"):
        Game(make_questions(), clock=clock).restore(data)
