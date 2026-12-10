"""The FastAPI web app: decides which file or data each URL returns."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# This file is src/server/main.py, so:
SRC_DIR = Path(__file__).resolve().parent.parent  # src/
PROJECT_DIR = SRC_DIR.parent                      # the project root (questions.json etc.)
STATIC_DIR = SRC_DIR / "static"

def _ignore_dropped_connections(loop, context):
    """On Windows, Python prints a scary traceback ("ConnectionResetError: [WinError
    10054] An existing connection was forcibly closed by the remote host") whenever a
    phone or tab drops its connection abruptly. It's harmless and happens all the time
    with phones, so hide exactly that error and keep showing everything else."""
    if isinstance(context.get("exception"), ConnectionResetError):
        return
    loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(app):
    """Runs once when the server starts (before `yield`) and once when it stops."""
    asyncio.get_running_loop().set_exception_handler(_ignore_dropped_connections)
    yield


app = FastAPI(title="Jeopardy Buzzer", lifespan=lifespan)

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


@app.get("/board")
def board():
    """The TV screen."""
    return FileResponse(STATIC_DIR / "board.html")


@app.get("/host")
def host():
    """Host controls (asks for the PIN)."""
    return FileResponse(STATIC_DIR / "host.html")


@app.get("/remote")
def remote():
    """The host's phone remote (asks for the PIN)."""
    return FileResponse(STATIC_DIR / "remote.html")


@app.get("/buzz")
def buzz():
    """A team's buzzer: /buzz?team=3. Without a team number it shows a list to pick from."""
    return FileResponse(STATIC_DIR / "buzz.html")


@app.get("/dev")
def dev():
    """Bare-bones test page: every action as a button, plus the raw state."""
    return FileResponse(STATIC_DIR / "dev.html")


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    """Every page's live connection. run.py puts the Hub in app.state before starting."""
    await ws.app.state.hub.serve(ws)
