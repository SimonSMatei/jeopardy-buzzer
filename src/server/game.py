"""The rules of the game, with no web code.

The web server (step 4) calls these methods when a page sends an action, then sends
state_for_board() / state_for_host() back out to the pages. Keeping the rules here
means they can be tested with plain Python (see tests/test_game.py).

Who buzzed first: the server handles one message at a time, and buzz() never pauses
part-way through (no `await` inside), so two buzzes can never be judged at the same
moment. Whichever arrives first gets in; the second sees "someone else was first".
"""

from __future__ import annotations

import copy
import time
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Callable

from .questions import Clue, QuestionSet

# Team N always gets color N. (name, hex color for the pages)
TEAM_COLORS = [
    ("Blue", "#1f6feb"),
    ("Red", "#e5383b"),
    ("Yellow", "#f7c948"),
    ("Green", "#2fb344"),
    ("Purple", "#8e44ad"),
    ("Orange", "#f28c28"),
]
MIN_TEAMS = 4
MAX_TEAMS = 6
DEFAULT_TEAMS = 5
MAX_NAME_LENGTH = 24


class Phase(StrEnum):
    """Where the game is. StrEnum values turn straight into JSON text, e.g. "board"."""
    SETUP = "setup"          # choosing teams
    BOARD = "board"          # showing the grid
    CLUE = "clue"            # clue on screen, buzzing closed (host is reading)
    OPEN = "open"            # buzzing open
    ANSWERING = "answering"  # one team is in; the host judges Correct / Wrong
    REVEALED = "revealed"    # "no one got it": answer on screen


class BuzzResult(StrEnum):
    """What happened to a buzz. Goes into the buzz log later."""
    ACCEPTED = "accepted"
    NOT_OPEN = "not_open"          # pressed while buzzing was closed
    TOO_LATE = "too_late"          # another team was first
    ALREADY_WRONG = "already_wrong"  # this team already answered this clue wrong
    PENALTY = "penalty"            # still in the early-buzz penalty
    NO_SUCH_TEAM = "no_such_team"


class GameError(Exception):
    """A host action that isn't possible right now (e.g. Correct when no one buzzed).
    The message is shown to the host."""


@dataclass
class GameSettings:
    answer_seconds: float = 6.0      # default answer timer; a clue's "seconds" overrides it
    # Pause between the buzz and the countdown starting, while the board's banner flashes,
    # so everyone sees who buzzed first. Keep in step with the flash in board.css.
    answer_grace_seconds: float = 1.2
    deduct_on_wrong: bool = True
    early_penalty_seconds: float = 0.5  # 0 turns the early-buzz penalty off


@dataclass
class Team:
    number: int  # 1-6
    name: str
    color_name: str
    color: str
    score: int = 0


@dataclass
class _State:
    """Everything that changes during a game. Undo saves a full copy of this."""
    phase: Phase = Phase.SETUP
    teams: list[Team] = field(default_factory=list)
    used: set[tuple[int, int]] = field(default_factory=set)  # (category, row) done
    current: tuple[int, int] | None = None   # (category, row) on screen
    buzzed_team: int | None = None           # who is answering
    answer_started: float | None = None      # clock time they got in (for the timer)
    wrong_teams: set[int] = field(default_factory=set)   # answered this clue wrong
    # Early-buzz penalty: team -> clock time until which it can't buzz
    penalty_until: dict[int, float] = field(default_factory=dict)
    result: dict | None = None               # after Correct: {"team": 2, "points": 300}


class Game:
    def __init__(
        self,
        questions: QuestionSet,
        settings: GameSettings | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.questions = questions
        self.settings = settings or GameSettings()
        # The clock is passed in so tests can control time. time.monotonic never jumps
        # (unlike the wall clock, which can change if Windows syncs the time).
        self.clock = clock
        self._s = _State()
        # Each entry: (what it undoes, e.g. "Correct: Shepherds +300", the saved state)
        self._undo_stack: list[tuple[str, _State]] = []

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def setup(self, team_count: int, names: list[str] | None = None) -> None:
        """Start a new game with 4-6 teams. Blank or missing names use the color name."""
        if not MIN_TEAMS <= team_count <= MAX_TEAMS:
            raise GameError(f"Choose between {MIN_TEAMS} and {MAX_TEAMS} teams.")
        names = names or []
        teams = []
        for i in range(team_count):
            color_name, color = TEAM_COLORS[i]
            name = names[i].strip()[:MAX_NAME_LENGTH] if i < len(names) else ""
            teams.append(Team(i + 1, name or color_name, color_name, color))
        self._s = _State(phase=Phase.BOARD, teams=teams)
        self._undo_stack.clear()

    def reset(self) -> None:
        """Back to the setup screen. Scores and used clues are wiped; can't be undone."""
        self._s = _State(phase=Phase.SETUP, teams=self._s.teams)
        for team in self._s.teams:
            team.score = 0
        self._undo_stack.clear()

    # ------------------------------------------------------------------
    # Playing a clue
    # ------------------------------------------------------------------

    def select_clue(self, category: int, row: int) -> None:
        """Show a clue. Works from the board, or straight from a revealed answer (which
        is then closed), so the host can pick the next clue without pressing Esc."""
        if self._s.phase not in (Phase.BOARD, Phase.REVEALED):
            raise GameError("Finish this clue before picking another one.")
        if not (0 <= category < len(self.questions.categories)
                and 0 <= row < len(self.questions.categories[category].clues)):
            raise GameError("That clue doesn't exist.")
        if (category, row) in self._s.used:
            raise GameError("That clue has already been played.")
        s = self._s
        s.phase = Phase.CLUE
        s.current = (category, row)
        s.buzzed_team = None
        s.answer_started = None
        s.wrong_teams = set()
        s.penalty_until = {}
        s.result = None

    def open_buzzing(self) -> None:
        self._require(Phase.CLUE, "Buzzing can only be opened while a clue is showing.")
        if self._teams_left() == 0:
            raise GameError("Every team has already answered this clue.")
        self._open()

    def buzz(self, team: int) -> BuzzResult:
        """A team pressed its buzzer. Returns what happened (and never raises)."""
        s = self._s
        if not any(t.number == team for t in s.teams):
            return BuzzResult.NO_SUCH_TEAM
        if team in s.wrong_teams:
            return BuzzResult.ALREADY_WRONG

        if s.phase == Phase.OPEN:
            if self.penalty_left(team) > 0:
                return BuzzResult.PENALTY
            # First valid buzz: this team is in. Everyone else is now TOO_LATE.
            s.phase = Phase.ANSWERING
            s.buzzed_team = team
            s.answer_started = self.clock()
            return BuzzResult.ACCEPTED

        if s.phase == Phase.ANSWERING:
            if team != s.buzzed_team:
                # Buzzing is closed while someone answers. If they get it wrong, buzzing
                # reopens, so this press still counts as early.
                self._start_penalty(team)
            return BuzzResult.TOO_LATE

        if s.phase == Phase.CLUE:
            self._start_penalty(team)  # pressed before the host opened buzzing
        return BuzzResult.NOT_OPEN

    def correct(self) -> None:
        """Award the points and show the answer (with who got it) on the board.
        The host then picks the next clue or goes back to the board."""
        self._require(Phase.ANSWERING, "No team is answering right now.")
        s = self._s
        team = self._team(s.buzzed_team)
        value = self._current_clue().value
        self._save_undo(f"Correct: {team.name} +{value}")
        team.score += value
        s.used.add(s.current)
        s.result = {"team": team.number, "points": value}
        s.phase = Phase.REVEALED
        s.buzzed_team = None
        s.answer_started = None

    def wrong(self) -> None:
        """Take the points off (if that setting is on), lock the team out of this clue
        and reopen buzzing for the others. The answer stays hidden."""
        self._require(Phase.ANSWERING, "No team is answering right now.")
        s = self._s
        team = self._team(s.buzzed_team)
        value = self._current_clue().value
        if self.settings.deduct_on_wrong:
            self._save_undo(f"Wrong: {team.name} -{value}")
            team.score -= value
        else:
            self._save_undo(f"Wrong: {team.name}")
        s.wrong_teams.add(team.number)
        s.buzzed_team = None
        s.answer_started = None
        if self._teams_left() > 0:
            self._open()  # reopen for the teams that haven't tried yet
        else:
            s.phase = Phase.CLUE  # everyone tried; host presses "Reveal answer"

    def reveal_answer(self) -> None:
        """No one got it: show the answer and close the clue without scoring."""
        s = self._s
        if s.phase == Phase.ANSWERING:
            raise GameError("A team is answering: mark it Correct or Wrong first.")
        if s.phase not in (Phase.CLUE, Phase.OPEN):
            raise GameError("There's no clue to reveal.")
        self._save_undo("Reveal answer")
        s.used.add(s.current)
        s.phase = Phase.REVEALED

    def back_to_board(self) -> None:
        """Esc / "Back to board". From an untouched clue (picked by mistake), the clue
        stays playable. Once a team has answered it wrong, it's used up."""
        s = self._s
        if s.phase == Phase.ANSWERING:
            raise GameError("A team is answering: mark it Correct or Wrong first.")
        if s.phase not in (Phase.CLUE, Phase.OPEN, Phase.REVEALED):
            return  # already on the board (or in setup): nothing to do
        if s.wrong_teams:
            s.used.add(s.current)
        self._back_to_board()

    # ------------------------------------------------------------------
    # Fixing mistakes
    # ------------------------------------------------------------------

    def adjust_score(self, team: int, amount: int) -> None:
        if self._s.phase == Phase.SETUP:
            raise GameError("The game hasn't started yet.")
        if amount == 0:
            raise GameError("Enter an amount other than 0.")
        target = self._team(team)  # raises if there's no such team
        self._save_undo(f"Score fix: {target.name} {amount:+d}")
        target.score += amount

    def undo(self) -> None:
        """Put the game back exactly as it was before the last scoring action
        (Correct, Wrong, Reveal answer, or a manual score change)."""
        if not self._undo_stack:
            raise GameError("Nothing to undo.")
        _label, self._s = self._undo_stack.pop()
        if self._s.phase == Phase.ANSWERING:
            self._s.answer_started = self.clock()  # restart their answer timer

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def undo_label(self) -> str | None:
        """What Undo would undo, e.g. "Correct: Shepherds +300" (None if nothing)."""
        return self._undo_stack[-1][0] if self._undo_stack else None

    # ------------------------------------------------------------------
    # Saving and restoring (so a restart doesn't lose the game)
    # ------------------------------------------------------------------

    def snapshot(self) -> dict:
        """Everything needed to carry on after a restart, as plain JSON-ready data.
        Clock times (answer timer, early-buzz penalties) aren't saved: they mean nothing
        after a restart. restore() restarts the answer timer instead."""
        return {
            "version": SAVE_VERSION,
            "board_shape": self._board_shape(),
            "state": _state_to_dict(self._s),
            "undo": [{"label": label, "state": _state_to_dict(s)}
                     for label, s in self._undo_stack],
        }

    def restore(self, data: dict) -> None:
        """Carry on from a snapshot(). Raises ValueError if it doesn't fit these questions
        (e.g. the questions file now has a different number of clues)."""
        if data.get("version") != SAVE_VERSION:
            raise ValueError("it was saved by a different version of this app")
        if data.get("board_shape") != self._board_shape():
            raise ValueError("the questions file has changed shape since it was saved")
        try:
            state = _state_from_dict(data["state"])
            undo = [(u["label"], _state_from_dict(u["state"])) for u in data["undo"]]
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"it's damaged ({e!r})") from e
        self._s = state
        self._undo_stack = undo
        if state.phase == Phase.ANSWERING:
            state.answer_started = self.clock()  # their answer timer starts again

    @property
    def summary(self) -> str:
        """One line for the server window, e.g. "5 teams, 12 clues played"."""
        if self._s.phase == Phase.SETUP:
            return "on the setup screen"
        played = len(self._s.used)
        return f"{len(self._s.teams)} teams, {played} clue{'' if played == 1 else 's'} played"

    def _board_shape(self) -> list[int]:
        # Number of clues in each category. Fixing a typo in a clue keeps the same shape,
        # so the saved game still fits; adding or removing clues doesn't.
        return [len(c.clues) for c in self.questions.categories]

    # ------------------------------------------------------------------
    # What the pages get to see
    # ------------------------------------------------------------------

    def state_for_board(self) -> dict:
        """For /board and the team phones: never contains the answer until the clue is
        over (after Correct or Reveal answer), when it's meant to be shown."""
        s = self._s
        state = {
            "title": self.questions.title,
            "phase": s.phase,
            "teams": [
                {"number": t.number, "name": t.name, "color": t.color, "score": t.score}
                for t in s.teams
            ],
            "values": [c.value for c in self.questions.categories[0].clues],
            "categories": [
                {"name": cat.name,
                 "used": [(ci, r) in s.used for r in range(len(cat.clues))]}
                for ci, cat in enumerate(self.questions.categories)
            ],
            "clue": None,
            "buzzed_team": s.buzzed_team,
            "wrong_teams": sorted(s.wrong_teams),
            "answer_seconds": None,
            "answer_seconds_left": None,
            "answer_grace_left": None,
            "result": s.result if s.phase == Phase.REVEALED else None,
        }
        if s.current is not None and s.phase != Phase.BOARD:
            ci, row = s.current
            clue = self._current_clue()
            state["clue"] = {
                "category": self.questions.categories[ci].name,
                "category_index": ci,
                "row": row,
                "value": clue.value,
                "text": clue.clue,
            }
            if s.phase == Phase.REVEALED:
                state["clue"]["answer"] = clue.answer
        if s.phase == Phase.ANSWERING:
            total = self._answer_seconds()
            since_buzz = self.clock() - s.answer_started
            grace_left = max(0.0, self.settings.answer_grace_seconds - since_buzz)
            counted = max(0.0, since_buzz - self.settings.answer_grace_seconds)
            state["answer_seconds"] = total
            # The countdown only starts once the grace pause is over.
            state["answer_grace_left"] = round(grace_left, 2)
            state["answer_seconds_left"] = max(0.0, round(total - counted, 2))
        return state

    def state_for_host(self) -> dict:
        """For /host and /remote: everything the board sees, plus the answer."""
        state = self.state_for_board()
        if state["clue"] is not None:
            state["clue"]["answer"] = self._current_clue().answer
        state["can_undo"] = self.can_undo
        state["undo_label"] = self.undo_label
        # For the setup screen: the colors teams 1-6 get (one list, kept here).
        state["team_colors"] = [{"name": n, "color": c} for n, c in TEAM_COLORS]
        state["settings"] = {
            "answer_seconds": self.settings.answer_seconds,
            "answer_grace_seconds": self.settings.answer_grace_seconds,
            "deduct_on_wrong": self.settings.deduct_on_wrong,
            "early_penalty_seconds": self.settings.early_penalty_seconds,
        }
        return state

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def phase(self) -> Phase:
        return self._s.phase

    @property
    def team_numbers(self) -> list[int]:
        return [t.number for t in self._s.teams]

    def penalty_left(self, team: int) -> float:
        """Seconds until this team may buzz again after pressing too early (0 = now)."""
        return max(0.0, self._s.penalty_until.get(team, 0.0) - self.clock())

    def score(self, team: int) -> int:
        return self._team(team).score

    def _require(self, phase: Phase, message: str) -> None:
        if self._s.phase != phase:
            raise GameError(message)

    def _team(self, number: int) -> Team:
        for t in self._s.teams:
            if t.number == number:
                return t
        raise GameError(f"There's no team {number}.")

    def _current_clue(self) -> Clue:
        ci, row = self._s.current
        return self.questions.categories[ci].clues[row]

    def _answer_seconds(self) -> float:
        return self._current_clue().seconds or self.settings.answer_seconds

    def _teams_left(self) -> int:
        return sum(1 for t in self._s.teams if t.number not in self._s.wrong_teams)

    def _open(self) -> None:
        self._s.phase = Phase.OPEN

    def _start_penalty(self, team: int) -> None:
        """Pressed too early: no buzzing for a moment, counted from this press. Pressing
        early again restarts it, so mashing hurts but one stray touch is soon over."""
        self._s.penalty_until[team] = self.clock() + self.settings.early_penalty_seconds

    def _back_to_board(self) -> None:
        s = self._s
        s.phase = Phase.BOARD
        s.current = None
        s.buzzed_team = None
        s.answer_started = None
        s.result = None

    def _save_undo(self, label: str) -> None:
        """Remember the state as it is right now, before a scoring action changes it.
        label says what the action was, for the host's Undo button."""
        # deepcopy = a full independent copy, so later changes don't touch the saved one.
        self._undo_stack.append((label, copy.deepcopy(self._s)))


# ----------------------------------------------------------------------
# Turning the state into JSON and back (for state.json)
# ----------------------------------------------------------------------

SAVE_VERSION = 1  # bump if the saved format changes, so old files aren't misread


def _state_to_dict(s: _State) -> dict:
    return {
        "phase": s.phase,
        "teams": [asdict(t) for t in s.teams],
        "used": sorted(list(u) for u in s.used),  # JSON has no sets or tuples
        "current": list(s.current) if s.current else None,
        "buzzed_team": s.buzzed_team,
        "wrong_teams": sorted(s.wrong_teams),
        "result": s.result,
    }


def _state_from_dict(d: dict) -> _State:
    return _State(
        phase=Phase(d["phase"]),
        teams=[Team(**t) for t in d["teams"]],
        used={(c, r) for c, r in d["used"]},
        current=tuple(d["current"]) if d["current"] else None,
        buzzed_team=d["buzzed_team"],
        wrong_teams=set(d["wrong_teams"]),
        result=d["result"],
    )
