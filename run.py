"""Start the Jeopardy buzzer server.

Usage:
    python run.py                  uses questions.json
    python run.py other-file.json  uses another questions file
"""

import sys
from pathlib import Path

import uvicorn

from src.server.game import Game
from src.server.hub import Hub, make_pin
from src.server.main import app
from src.server.network import get_local_ips
from src.server.questions import QuestionsError, load_questions, summary
from src.server.theme import pick_theme

PORT = 8000
DEFAULT_QUESTIONS = Path("questions.json")
EXAMPLE_QUESTIONS = Path("questions.example.json")


def main() -> None:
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
    pin = make_pin()  # TODO (milestone 3): let config.json set a fixed PIN
    theme = pick_theme()  # TODO (milestone 3): let config.json force a theme
    app.state.hub = Hub(Game(questions), pin, theme)

    ips = get_local_ips()
    print()
    print("=" * 50)
    print("  Jeopardy Buzzer is starting")
    print(f"  Questions: {summary(questions)}")
    print(f"  Theme: {theme}")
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
    print(f"  Host PIN: {pin}")
    print("  Press Ctrl+C to stop.")
    print("=" * 50)
    print()

    # 0.0.0.0 = accept connections from other devices, not just this laptop.
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
