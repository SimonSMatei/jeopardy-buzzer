"""Live connections between the server and every open page (WebSockets).

How a page talks to the server:
  1. It connects to /ws and first sends who it is:
       {"type": "hello", "role": "board"}
       {"type": "hello", "role": "team", "team": 3}
       {"type": "hello", "role": "host", "pin": "1234"}
  2. The server replies {"type": "welcome", ...}, then {"type": "state", "state": {...}}.
  3. The page sends actions, e.g. {"type": "buzz"} or {"type": "correct"}.
  4. After every change, the server sends the new state to every page: host pages get
     state_for_host() (with answers), everyone else gets state_for_board().
  Problems come back to the sender only, as {"type": "error", "message": "..."}.

Keeping connections honest:
  - Every 2 s the server sends {"type": "ping", "t": ...}; pages answer {"type": "pong"}
    with the same t. The round trip is each page's ping, shown on the host page.
  - A page that says nothing for 6 s (a phone that went to sleep, Wi-Fi gone) is
    dropped, so it never looks connected when it isn't. The page then reconnects.
  - One device per team: when a second device opens a team's buzzer, the older one is
    closed with code 4001 and told it was replaced. It doesn't reconnect by itself.

Security lives here, not in the pages (anyone can edit a page in their browser):
  - Host actions need a connection that said hello with the right PIN.
  - A team phone can only buzz for its own team.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from dataclasses import dataclass, field
from typing import Callable

from fastapi import WebSocket, WebSocketDisconnect

from .game import BuzzResult, Game, GameError

# Close codes the pages understand (4000-4999 are free for apps to use).
CLOSE_BAD_HELLO = 4000
CLOSE_WRONG_PIN = 4003  # the page should ask for the PIN again, not keep retrying
CLOSE_REPLACED = 4001   # another device took over this team: don't reconnect
CLOSE_SILENT = 4008     # stopped answering pings


def _int(msg: dict, key: str) -> int:
    value = msg.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise GameError(f'"{key}" must be a whole number.')
    return value


def _names(msg: dict) -> list[str]:
    names = msg.get("names") or []
    if not isinstance(names, list):
        raise GameError('"names" must be a list.')
    return [n if isinstance(n, str) else "" for n in names]


# Every host action: message type -> what it does to the game.
HOST_ACTIONS = {
    "setup":         lambda g, m: g.setup(_int(m, "team_count"), _names(m)),
    "select_clue":   lambda g, m: g.select_clue(_int(m, "category"), _int(m, "row")),
    "open_buzzing":  lambda g, m: g.open_buzzing(),
    "correct":       lambda g, m: g.correct(),
    "wrong":         lambda g, m: g.wrong(),
    "reveal_answer": lambda g, m: g.reveal_answer(),
    "back_to_board": lambda g, m: g.back_to_board(),
    "adjust_score":  lambda g, m: g.adjust_score(_int(m, "team"), _int(m, "amount")),
    "undo":          lambda g, m: g.undo(),
    "reset":         lambda g, m: g.reset(),
}


@dataclass(eq=False)  # eq=False: each Client is unique, so it can go in a set
class Client:
    ws: WebSocket
    role: str              # "board", "team" or "host"
    team: int | None = None
    ping_ms: float | None = None  # last measured round trip
    last_heard: float = field(default_factory=time.monotonic)  # last message from it

    @property
    def is_host(self) -> bool:
        return self.role == "host"


class HelloError(Exception):
    def __init__(self, message: str, code: int = CLOSE_BAD_HELLO):
        super().__init__(message)
        self.code = code


class Hub:
    def __init__(self, game: Game, pin: str, theme: str = "classic",
                 remote_mode: str = "tap", ping_interval: float = 2.0,
                 silent_after: float = 6.0, sounds: bool = True,
                 save: Callable[[dict], None] | None = None):
        self.game = game
        self.pin = pin
        # Sent to every page in its welcome message:
        self.theme = theme
        self.remote_mode = remote_mode  # phone remote: "tap" or "hold" to open buzzers
        self.sounds = sounds            # the TV board plays sounds
        self.save = save                # called with game.snapshot() after every change
        self.clients: set[Client] = set()
        self.ping_interval = ping_interval
        self.silent_after = silent_after
        self.takeovers: dict[int, int] = {}  # team -> times another device took over
        self._pinger: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # One connection, from hello to goodbye
    # ------------------------------------------------------------------

    async def serve(self, ws: WebSocket) -> None:
        await ws.accept()
        try:
            client = self._check_hello(ws, await self._receive(ws))
        except HelloError as e:
            await ws.send_json({"type": "error", "message": str(e)})
            await ws.close(code=e.code)
            return
        except WebSocketDisconnect:
            return

        if client.role == "team":
            await self._replace_older_devices(client.team)
        self.clients.add(client)
        self._start_pinger()
        try:
            await ws.send_json({"type": "welcome", "role": client.role, "team": client.team,
                                "theme": self.theme, "remote_mode": self.remote_mode,
                                "sounds": self.sounds})
            await self._send_state(client, *self._states())
            await self.send_connections()
            while True:
                msg = await self._receive(ws)
                client.last_heard = time.monotonic()
                await self._handle(client, msg)
        except WebSocketDisconnect:
            pass
        finally:
            self.clients.discard(client)
            await self.send_connections()

    async def _receive(self, ws: WebSocket) -> dict:
        """Next message as a dict. Garbage becomes an empty dict (-> "unknown message")."""
        text = await ws.receive_text()
        try:
            msg = json.loads(text)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}

    def _check_hello(self, ws: WebSocket, msg: dict) -> Client:
        if msg.get("type") != "hello":
            raise HelloError('The first message must be {"type": "hello", ...}.')
        role = msg.get("role")
        if role == "board":
            return Client(ws, "board")
        if role == "team":
            team = msg.get("team")
            if isinstance(team, bool) or not isinstance(team, int) or not 1 <= team <= 6:
                raise HelloError("Team must be a number from 1 to 6.")
            return Client(ws, "team", team)
        if role == "host":
            # compare_digest takes the same time whether the PIN is close or not, so
            # timing can't give away digits. (Overkill here, but it's free.)
            if not secrets.compare_digest(str(msg.get("pin", "")), self.pin):
                raise HelloError("Wrong PIN.", CLOSE_WRONG_PIN)
            return Client(ws, "host")
        raise HelloError('Role must be "board", "team" or "host".')

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------

    async def _handle(self, client: Client, msg: dict) -> None:
        kind = msg.get("type")

        if kind == "pong":
            sent = msg.get("t")
            if isinstance(sent, (int, float)) and not isinstance(sent, bool):
                client.ping_ms = round(time.monotonic() * 1000 - sent, 1)
        elif kind == "buzz":
            await self._buzz(client, msg)
        elif kind in HOST_ACTIONS:
            if not client.is_host:
                await self._error(client, "Only the host can do that.")
                return
            try:
                HOST_ACTIONS[kind](self.game, msg)
            except GameError as e:
                await self._error(client, str(e))
                return
            await self.broadcast()
        else:
            await self._error(client, f"Unknown message type: {kind!r}")

    async def _buzz(self, client: Client, msg: dict) -> None:
        if client.role == "team":
            team = client.team  # a phone can only ever buzz for its own team
        else:
            # Board and host pages turn keys 1-6 into buzzes (keyboard buzzers).
            try:
                team = _int(msg, "team")
            except GameError as e:
                await self._error(client, str(e))
                return

        # The decision happens here, in one go, with no `await` in between: two
        # buzzes can't both win. (See the note at the top of game.py.)
        result = self.game.buzz(team)

        await client.ws.send_json({"type": "buzz_result", "team": team, "result": result,
                                   "penalty_left": round(self.game.penalty_left(team), 3)})
        if result == BuzzResult.ACCEPTED:
            await self.broadcast()

    async def _error(self, client: Client, message: str) -> None:
        await client.ws.send_json({"type": "error", "message": message})

    # ------------------------------------------------------------------
    # Sending state
    # ------------------------------------------------------------------

    def _states(self) -> tuple[dict, dict]:
        return self.game.state_for_board(), self.game.state_for_host()

    async def _send_state(self, client: Client, board_state: dict, host_state: dict) -> None:
        state = host_state if client.is_host else board_state
        await client.ws.send_json({"type": "state", "state": state})

    async def broadcast(self) -> None:
        """Send the current state to every connected page, all at once. Every change to
        the game comes through here, so it's also where the game gets saved."""
        self._save()
        board_state, host_state = self._states()
        clients = list(self.clients)
        results = await asyncio.gather(
            *(self._send_state(c, board_state, host_state) for c in clients),
            return_exceptions=True,  # one dead connection mustn't stop the others
        )
        for client, result in zip(clients, results):
            if isinstance(result, Exception):
                self.clients.discard(client)

    def _save(self) -> None:
        if self.save is None:
            return
        try:
            self.save(self.game.snapshot())
        except OSError as e:
            # Don't stop the game over it, but make it visible in the server window.
            print(f"WARNING: couldn't save the game: {e}")

    # ------------------------------------------------------------------
    # Pings, silent pages and the host's connection panel
    # ------------------------------------------------------------------

    def _start_pinger(self) -> None:
        if self._pinger is None or self._pinger.done():
            self._pinger = asyncio.create_task(self._ping_loop())

    async def _ping_loop(self) -> None:
        while self.clients:  # stops when every page has gone; the next one restarts it
            await asyncio.sleep(self.ping_interval)
            await self.ping_round()

    async def ping_round(self) -> None:
        now = time.monotonic()
        for client in list(self.clients):
            if now - client.last_heard > self.silent_after:
                await self._drop(client, CLOSE_SILENT)
        clients = list(self.clients)
        ping = {"type": "ping", "t": round(now * 1000, 1)}
        results = await asyncio.gather(*(c.ws.send_json(ping) for c in clients),
                                       return_exceptions=True)
        for client, result in zip(clients, results):
            if isinstance(result, Exception):
                self.clients.discard(client)
        await self.send_connections()

    async def _replace_older_devices(self, team: int) -> None:
        for old in [c for c in self.clients if c.team == team]:
            self.takeovers[team] = self.takeovers.get(team, 0) + 1
            await self._drop(old, CLOSE_REPLACED, {"type": "replaced"})

    async def _drop(self, client: Client, code: int, last_words: dict | None = None) -> None:
        """Forget a page and close its connection (without waiting long: it may be dead)."""
        self.clients.discard(client)
        try:
            if last_words:
                await asyncio.wait_for(client.ws.send_json(last_words), 1)
            await asyncio.wait_for(client.ws.close(code=code), 1)
        except Exception:
            pass  # already gone

    def connections(self) -> dict:
        """For the host page: which teams have a device connected, and their ping."""
        teams = []
        for number in sorted(set(self.game.team_numbers) | {c.team for c in self.clients
                                                              if c.team is not None}):
            device = next((c for c in self.clients if c.team == number), None)
            teams.append({
                "team": number,
                "connected": device is not None,
                "ping_ms": device.ping_ms if device else None,
                "takeovers": self.takeovers.get(number, 0),
            })
        return {
            "type": "connections",
            "teams": teams,
            "hosts": [c.ping_ms for c in self.clients if c.is_host],
            "boards": sum(1 for c in self.clients if c.role == "board"),
        }

    async def send_connections(self) -> None:
        report = self.connections()
        for client in [c for c in self.clients if c.is_host]:
            try:
                await client.ws.send_json(report)
            except Exception:
                self.clients.discard(client)


def make_pin() -> str:
    """A random 4-digit PIN, e.g. "0427"."""
    return f"{secrets.randbelow(10_000):04d}"
