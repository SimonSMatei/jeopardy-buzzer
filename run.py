"""Start the Jeopardy buzzer server.

Usage:
    python run.py                  uses questions.json
    python run.py other-file.json  uses another questions file

Settings come from config.json if it exists (see config.example.json). The game is saved
to state.json after every change; starting again carries on the same game. Use "Reset
game" on the host page to start a new one.
"""

import sys
from pathlib import Path

import uvicorn

from src.server.config import ConfigError, load_config
from src.server.game import Game
from src.server.hub import Hub, make_pin
from src.server.main import app
from src.server.network import get_local_ips
from src.server.questions import QuestionsError, load_questions, summary
from src.server.storage import load_state, save_state, set_aside
from src.server.theme import pick_theme

PORT = 8000
DEFAULT_QUESTIONS = Path("questions.json")
EXAMPLE_QUESTIONS = Path("questions.example.json")


def main() -> None:
    try:
        config = load_config()
    except ConfigError as e:
        print(e)
        sys.exit(1)

    questions_file = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_QUESTIONS
    try:
        questions = load_questions(questions_file)
    except QuestionsError as e:
        print(e)
        if not questions_file.exists():
            print(f"To play the sample clues instead:  python run.py {EXAMPLE_QUESTIONS}")
        else:
            print("Fix the file and run again.")
        sys.exit(1)
    app.state.questions = questions  # the rest of the app reads them from here
    pin = config.pin or make_pin()
    theme = pick_theme(config.theme)
    game = Game(questions, config.game_settings())
    saved = restore_saved_game(game)
    app.state.hub = Hub(game, pin, theme, remote_mode=config.remote_mode,
                        sounds=config.sounds, save=save_state)

    ips = get_local_ips()
    print()
    print("=" * 50)
    print("  Jeopardy Buzzer is starting")
    print(f"  Questions: {summary(questions)}")
    print(f"  Theme: {theme}")
    print(f"  Game: {saved}")
    print(f"  On this laptop:   http://localhost:{PORT}")
    if ips:
        print(f"  On other devices: http://{ips[0]}:{PORT}")
        for ip in ips[1:]:
            print(f"     or maybe:      http://{ip}:{PORT}")
        if len(ips) > 1:
            print("  (This laptop is on several networks. If phones can't connect")
            print("   to the first address, try the others.)")
    else:
        print("  WARNING: not connected to any network, so phones can't connect.")
    print(f"  Host PIN: {pin}" + ("" if config.pin else "  (random: set one in config.json)"))
    print("  Press Ctrl+C to stop.")
    print("=" * 50)
    print()

    # 0.0.0.0 = accept connections from other devices, not just this laptop.
    uvicorn.run(app, host="0.0.0.0", port=PORT)


def restore_saved_game(game: Game) -> str:
    """Carry on the game in state.json, if there is one. Returns a line for the window."""
    try:
        data = load_state()
        if data is None:
            return "new"
        game.restore(data)
        return f"carrying on the saved game ({game.summary})"
    except ValueError as e:
        kept = set_aside()
        return f"new (couldn't carry on the saved game: {e}; kept it as {kept.name})"


if __name__ == "__main__":
    main()
