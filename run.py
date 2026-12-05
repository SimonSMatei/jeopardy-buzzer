"""Start the Jeopardy buzzer server.

Usage:
    python run.py                  uses questions.json
    python run.py other-file.json  uses another questions file
"""

import socket
import sys
from pathlib import Path

import uvicorn

from src.server.main import app
from src.server.questions import QuestionsError, load_questions, summary

PORT = 8000
DEFAULT_QUESTIONS = Path("questions.json")
EXAMPLE_QUESTIONS = Path("questions.example.json")


def get_local_ip() -> str:
    """Find this laptop's IP address on the local network (e.g. 192.168.1.23).

    Connecting a UDP socket sends no data; it only makes Windows pick the network
    interface it would use, so this works even without internet.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"  # not connected to any network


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

    ip = get_local_ip()
    print()
    print("=" * 50)
    print("  Jeopardy Buzzer is starting")
    print(f"  Questions: {summary(questions)}")
    print(f"  On this laptop:   http://localhost:{PORT}")
    print(f"  On other devices: http://{ip}:{PORT}")
    print("  Press Ctrl+C to stop.")
    print("=" * 50)
    print()

    # 0.0.0.0 = accept connections from other devices, not just this laptop.
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
