// A team's buzzer: /buzz?team=3. Every press is sent to the server, even when the button
// is grey: the server decides who was first, and counts presses that came too early.

import { Connection } from "./connection.js";
import { applyTheme } from "./theme.js";
import { keepScreenAwake } from "./wake.js";

const $ = (id) => document.getElementById(id);
const teamNumber = Number(new URLSearchParams(location.search).get("team"));

let conn = null;
let state = null;
let connected = false;
let replaced = false;   // another device took over this team
let penaltyUntil = 0;  // pressed too early: can't buzz until this time
let redrawTimer = null;

if (Number.isInteger(teamNumber) && teamNumber >= 1 && teamNumber <= 6) {
  startBuzzer();
} else {
  showTeamList();
}

function showTeamList() {
  for (let n = 1; n <= 6; n++) {
    const link = document.createElement("a");
    link.href = `/buzz?team=${n}`;
    link.textContent = `Team ${n}`;
    $("team-links").append(link);
  }
  $("pick-team").hidden = false;
}

function startBuzzer() {
  $("buzzer").hidden = false;
  $("team-name").textContent = `Team ${teamNumber}`;
  document.title = `Team ${teamNumber} - Buzzer`;

  conn = new Connection(() => ({ type: "hello", role: "team", team: teamNumber }), {
    onWelcome: (msg) => applyTheme(msg.theme, { snow: false }),
    onStatus: (isConnected) => {
      connected = isConnected;
      draw();
    },
    onState: (newState) => {
      state = newState;
      if (!["clue", "open", "answering"].includes(state.phase)) penaltyUntil = 0;
      draw();
    },
    onMessage: (msg) => {
      if (msg.type === "buzz_result") showResult(msg);
    },
    onReplaced: () => {
      replaced = true;
      draw();
    },
  });
  keepScreenAwake();

  // pointerdown = the instant a finger lands (or a mouse button goes down). A "click"
  // would only come after the finger lifts again, which costs time.
  const button = $("button");
  button.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    press();
  });
  button.addEventListener("keydown", (event) => {
    if (!event.repeat && (event.key === " " || event.key === "Enter")) press();
  });
  for (const name of ["pointerup", "pointercancel", "pointerleave", "keyup"]) {
    button.addEventListener(name, () => button.classList.remove("pressed"));
  }
  document.addEventListener("contextmenu", (event) => event.preventDefault());
}

function press() {
  if (replaced) {
    // "Use this device instead": take the team back (the other device gets this message).
    replaced = false;
    conn.open();
    draw();
    return;
  }
  // If we're disconnected the press is dropped, never saved up to be sent later.
  if (!connected) return;
  conn.send({ type: "buzz" }); // first, before anything else: speed matters
  $("button").classList.add("pressed");
}

function showResult(msg) {
  if (msg.result === "accepted") {
    navigator.vibrate?.(200); // Android only; iPhones don't support it
    return;
  }
  // Pressed too early: the server says how long this team is locked out, from now.
  penaltyUntil = performance.now() + msg.penalty_left * 1000;
  draw();
}

// ---------------------------------------------------------------------------
// Drawing
// ---------------------------------------------------------------------------

function draw() {
  drawBadge();
  const [look, main, sub] = whatToShow();
  $("button").dataset.look = look;
  $("main-text").textContent = main;
  $("sub-text").textContent = sub;

  const me = state?.teams.find((t) => t.number === teamNumber);
  if (me) {
    $("team-name").textContent = me.name;
    $("buzzer").style.setProperty("--team-color", me.color);
  }

  // Draw again the moment "Too early!" runs out.
  clearTimeout(redrawTimer);
  const wait = penaltyUntil - performance.now();
  if (wait > 0) redrawTimer = setTimeout(draw, wait + 1);
}

// Returns [look, big text, small text].
function drawBadge() {
  $("connection").textContent = connected ? "CONNECTED" : replaced ? "NOT IN USE" : "DISCONNECTED";
  $("connection").className = connected ? "on" : "off";
}

function whatToShow() {
  if (replaced) {
    return ["locked", "Opened on another device", "Tap here to use this device instead"];
  }
  if (!connected) return ["locked", "Offline", "Reconnecting…"];
  if (!state || state.phase === "setup") return ["wait", "Wait…", "The game hasn't started yet"];

  if (!state.teams.some((t) => t.number === teamNumber)) {
    return ["locked", "Not playing", `There are only ${state.teams.length} teams in this game`];
  }

  const tooEarly = performance.now() < penaltyUntil;
  const lockedOut = state.wrong_teams.includes(teamNumber);

  if (state.phase === "answering") {
    if (state.buzzed_team === teamNumber) return ["in", "You're in!", "Answer now"];
    const other = state.teams.find((t) => t.number === state.buzzed_team);
    return ["locked", other.name, lockedOut ? "buzzed in. You're locked out" : "buzzed in first"];
  }
  if (lockedOut && ["clue", "open"].includes(state.phase)) {
    return ["locked", "Locked out", "until the next clue"];
  }
  if (tooEarly && ["clue", "open"].includes(state.phase)) {
    return ["early", "Too early!", "Wait for the button to light up"];
  }
  if (state.phase === "open") return ["open", "BUZZ!", ""];
  return ["wait", "Wait…", ""];
}
