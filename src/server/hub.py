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

Security lives here, not in the pages (anyone can edit a page in their browser):
  - Host actions need a connection that said hello with the right PIN.
  - A team phone can only buzz for its own team.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import dataclass

from fastapi import WebSocket, WebSocketDisconnect

from .game import BuzzResult, Game, GameError

# Close codes the pages understand (4000-4999 are free for apps to use).
CLOSE_BAD_HELLO = 4000
CLOSE_WRONG_PIN = 4003  # the page should ask for the PIN again, not keep retrying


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

    @property
    def is_host(self) -> bool:
        return self.role == "host"


class HelloError(Exception):
    def __init__(self, message: str, code: int = CLOSE_BAD_HELLO):
        super().__init__(message)
        self.code = code


class Hub:
    def __init__(self, game: Game, pin: str, theme: str = "classic",
                 remote_mode: str = "tap"):
        self.game = game
        self.pin = pin
        # Sent to every page in its welcome message:
        self.theme = theme
        self.remote_mode = remote_mode  # phone remote: "tap" or "hold" to open buzzers
        self.clients: set[Client] = set()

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

        self.clients.add(client)
        try:
            await ws.send_json({"type": "welcome", "role": client.role, "team": client.team,
                                "theme": self.theme, "remote_mode": self.remote_mode})
            await self._send_state(client, *self._states())
            while True:
                msg = await self._receive(ws)
                await self._handle(client, msg)
        except WebSocketDisconnect:
            pass
        finally:
            self.clients.discard(client)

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

        if kind == "buzz":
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
        """Send the current state to every connected page, all at once."""
        board_state, host_state = self._states()
        clients = list(self.clients)
        results = await asyncio.gather(
            *(self._send_state(c, board_state, host_state) for c in clients),
            return_exceptions=True,  # one dead connection mustn't stop the others
        )
        for client, result in zip(clients, results):
            if isinstance(result, Exception):
                self.clients.discard(client)


def make_pin() -> str:
    """A random 4-digit PIN, e.g. "0427"."""
    return f"{secrets.randbelow(10_000):04d}"
