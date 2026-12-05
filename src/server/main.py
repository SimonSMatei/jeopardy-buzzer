"""The FastAPI web app: decides which file or data each URL returns."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# This file is src/server/main.py, so:
SRC_DIR = Path(__file__).resolve().parent.parent  # src/
PROJECT_DIR = SRC_DIR.parent                      # the project root (questions.json etc.)
STATIC_DIR = SRC_DIR / "static"

app = FastAPI(title="Jeopardy Buzzer")

# Everything inside static/ is served as-is, e.g. static/style.css -> /static/style.css
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    """Landing page with links to the other pages."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Some browsers (Safari especially) ask for /favicon.ico no matter what the page says."""
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")
