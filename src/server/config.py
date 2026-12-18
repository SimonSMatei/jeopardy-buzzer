"""Settings from config.json (optional). Anything left out uses the default below.

Copy config.example.json to config.json and change what you need. config.json is kept
out of git because it can hold the host PIN.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from .game import GameSettings
from .theme import THEMES

CONFIG_FILE = Path("config.json")


class ConfigError(Exception):
    """config.json has a problem. The message says what to fix."""


@dataclass
class Config:
    pin: str | None = None          # None: a random PIN at every start
    theme: str = "auto"             # "auto" (Christmas in December), "christmas", "classic"
    remote_mode: str = "tap"        # phone remote: "tap" or "hold" to open buzzers
    sounds: bool = True             # the TV board plays sounds
    answer_seconds: float = 6.0     # answer timer; a clue's own "seconds" overrides it
    deduct_on_wrong: bool = True
    early_penalty_seconds: float = 0.5

    def game_settings(self) -> GameSettings:
        return GameSettings(answer_seconds=self.answer_seconds,
                            deduct_on_wrong=self.deduct_on_wrong,
                            early_penalty_seconds=self.early_penalty_seconds)


def load_config(path: Path = CONFIG_FILE) -> Config:
    if not path.exists():
        return Config()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise ConfigError(f"{path} isn't valid JSON: {e}") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must be a {{...}} object of settings.")
    return parse_config(data)


def parse_config(data: dict) -> Config:
    """Check every setting; report all the problems at once."""
    config = Config()
    known = Config.__dataclass_fields__
    problems = []
    for key, value in data.items():
        if key.startswith("_"):
            continue  # "_comment" etc.: notes for people reading the file
        if key not in known:
            problems.append(f'Unknown setting "{key}" (check the spelling).')
            continue
        problem = _check(key, value)
        if problem:
            problems.append(f'"{key}": {problem}')
        else:
            setattr(config, key, float(value) if key.endswith("seconds") else value)
    if problems:
        raise ConfigError("Problems in config.json:\n  " + "\n  ".join(problems))
    return config


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check(key: str, value) -> str | None:
    """What's wrong with one setting, or None if it's fine."""
    if key == "pin":
        if value is None:
            return None
        if not (isinstance(value, str) and value.isdigit() and 4 <= len(value) <= 8):
            return 'use 4-8 digits in quotes, e.g. "2412" (or null for a random PIN).'
    elif key == "theme":
        if value != "auto" and value not in THEMES:
            return f'use "auto", {", ".join(repr(t) for t in THEMES)}.'.replace("'", '"')
    elif key == "remote_mode":
        if value not in ("tap", "hold"):
            return 'use "tap" or "hold".'
    elif key in ("sounds", "deduct_on_wrong"):
        if not isinstance(value, bool):
            return "use true or false (no quotes)."
    elif key == "answer_seconds":
        if not _is_number(value) or value <= 0:
            return "use a number of seconds above 0."
    elif key == "early_penalty_seconds":
        if not _is_number(value) or value < 0:
            return "use a number of seconds (0 turns the penalty off)."
    return None
