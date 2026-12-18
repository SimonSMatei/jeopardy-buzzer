"""Saving the game to state.json after every change, and loading it at startup.

If the laptop restarts or the server window is closed by mistake, starting the server
again carries on the same game: same teams, scores and played clues.
"""

import json
import os
from pathlib import Path

STATE_FILE = Path("state.json")


def save_state(data: dict, path: Path = STATE_FILE) -> None:
    """Write the file safely: first to a temporary file, then swap it in. If the power
    goes out half-way through, the old state.json is still whole."""
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(temp, path)  # replaces in one step


def load_state(path: Path = STATE_FILE) -> dict | None:
    """The saved game, or None if there isn't one. Raises ValueError if it can't be read."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"it can't be read ({e})") from e


def set_aside(path: Path = STATE_FILE) -> Path:
    """Keep a save file we couldn't use (renamed, not deleted), and return its new name."""
    kept = path.with_name(path.stem + ".old.json")
    os.replace(path, kept)
    return kept
