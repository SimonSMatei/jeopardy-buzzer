// The host's phone remote. It shows one thing at a time:
//   board/revealed -> clue picker (with the last answer on top)
//   clue           -> clue + answer + the big OPEN BUZZERS button
//   open           -> "waiting for a team…"
//   answering      -> team name + countdown + Correct / Wrong
// Like the other pages it decides nothing itself; the server does.

import { HostLink } from "./host-link.js";
import { applyTheme } from "./theme.js";
import { keepScreenAwake } from "./wake.js";

const $ = (id) => document.getElementById(id);

let state = null;
let mode = "tap"; // how OPEN BUZZERS works: "tap" or "hold" (set by the server)

// ---------------------------------------------------------------------------
// Connecting
// ---------------------------------------------------------------------------

let disconnects = 0; // counts connection drops, so a hold that spans one is ignored

const link = new HostLink({
  onWelcome: (msg) => {
    applyTheme(msg.theme, { snow: false });
    // ?mode=hold or ?mode=tap in the address overrides the server's setting (to try it).
    mode = new URLSearchParams(location.search).get("mode") || msg.remote_mode || "tap";
    setUpOpenButton();
  },
  onState: render,
  onError: showToast,
  onStatus: (connected) => {
    if (!connected) {
      disconnects += 1;
      cancelHold();
    }
  },
  onNeedPin: (problem) => {
    $("pin-input").value = "";
    $("pin-error").textContent = problem;
    showView("v-pin");
  },
});

$("pin-form").addEventListener("submit", (event) => {
  event.preventDefault();
  $("pin-error").textContent = "";
  link.login($("pin-input").value);
});

const send = (msg) => link.send(msg);

// ---------------------------------------------------------------------------
// Drawing the state
// ---------------------------------------------------------------------------

function showView(id) {
  for (const view of document.querySelectorAll(".view")) {
    view.classList.toggle("active", view.id === id);
  }
}

function render(newState) {
  const previous = state;
  state = newState;
  document.title = `${state.title} - Remote`;

  for (const button of document.querySelectorAll(".undo-btn")) {
    button.disabled = !state.can_undo;
  }

  if (state.phase === "setup") {
    showView("v-setup");
  } else if (state.phase === "board" || state.phase === "revealed") {
    renderPicker();
    showView("v-pick");
  } else {
    renderClue();
    showView("v-clue");
  }

  if (isNewBuzz(previous, state)) alertNewBuzz();
  updateTimer();
}

const teamByNumber = (n) => state.teams.find((t) => t.number === n);

// ---- Clue picker ------------------------------------------------------------

function renderPicker() {
  $("pick-title").textContent = state.title;

  // After an answer was shown: what it was, and who got it (if anyone).
  const revealed = state.phase === "revealed";
  $("last-result").classList.toggle("show", revealed);
  if (revealed) {
    $("last-answer").textContent = state.clue.answer;
    const winner = state.result && teamByNumber(state.result.team);
    $("last-winner").replaceChildren();
    if (winner) {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.style.setProperty("--team-color", winner.color);
      chip.textContent = winner.name;
      $("last-winner").append(chip, ` +${state.result.points}`);
    } else {
      $("last-winner").textContent = "No one got it";
    }
  }

  const grid = $("grid");
  grid.style.gridTemplateColumns = `repeat(${state.categories.length}, 1fr)`;
  grid.style.gridTemplateRows = `auto repeat(${state.values.length}, 1fr)`;
  grid.replaceChildren();
  for (const category of state.categories) {
    const head = document.createElement("div");
    head.className = "cat";
    head.textContent = category.name;
    grid.append(head);
  }
  state.values.forEach((value, row) => {
    state.categories.forEach((category, ci) => {
      const button = document.createElement("button");
      button.textContent = value;
      if (category.used[row]) {
        button.classList.add("used");
        button.disabled = true;
      }
      button.addEventListener("click", () => send({ type: "select_clue", category: ci, row }));
      grid.append(button);
    });
  });
}

// ---- Playing a clue ------------------------------------------------------------

function renderClue() {
  const clue = state.clue;
  $("c-meta").textContent = `${clue.category} · ${clue.value}`;
  $("c-text").textContent = clue.text;
  $("c-answer").textContent = clue.answer;

  // Which part of the screen to show right now.
  let moment = state.phase; // "open" or "answering"
  if (state.phase === "clue") {
    const everyoneTried = state.wrong_teams.length === state.teams.length;
    moment = everyoneTried ? "all-wrong" : "ready";
  }
  for (const part of document.querySelectorAll("#v-clue [data-show]")) {
    part.classList.toggle("hidden", !part.dataset.show.split(" ").includes(moment));
  }

  if (state.phase === "answering") {
    const team = teamByNumber(state.buzzed_team);
    $("team-banner").style.setProperty("--team-color", team.color);
    $("team-name").textContent = team.name;
  }
}

// ---------------------------------------------------------------------------
// A team buzzed: vibrate (Android) and flash the screen in their color
// ---------------------------------------------------------------------------

function isNewBuzz(before, now) {
  if (now.phase !== "answering") return false;
  if (!before || before.phase !== "answering") return true;
  return before.buzzed_team !== now.buzzed_team;
}

function alertNewBuzz() {
  navigator.vibrate?.([200, 80, 200]); // iPhones ignore this; the flash still shows
  const team = teamByNumber(state.buzzed_team);
  document.body.style.setProperty("--flash-color", team.color);
  document.body.classList.remove("buzz-flash");
  void document.body.offsetWidth; // restart the animation
  document.body.classList.add("buzz-flash");
}

// ---------------------------------------------------------------------------
// Answer countdown (same timing as the TV). At zero the screen turns red.
// ---------------------------------------------------------------------------

let deadline = null;

function updateTimer() {
  if (state.phase !== "answering") {
    deadline = null;
    document.body.classList.remove("time-up");
    return;
  }
  deadline = performance.now()
    + (state.answer_grace_left + state.answer_seconds_left) * 1000;
}

setInterval(() => {
  if (deadline === null) return;
  const left = Math.max(0, (deadline - performance.now()) / 1000);
  $("team-timer").textContent = left > 0 ? Math.ceil(Math.min(left, state.answer_seconds)) : "TIME!";
  if (left === 0 && !document.body.classList.contains("time-up")) {
    document.body.classList.add("time-up");
    navigator.vibrate?.(600);
  }
}, 100);

// ---------------------------------------------------------------------------
// OPEN BUZZERS: tap mode or hold mode
// ---------------------------------------------------------------------------

const openButton = $("open-btn");
let hold = null; // while holding: { disconnects } as it was when the hold started

function setUpOpenButton() {
  openButton.textContent = mode === "hold"
    ? "HOLD while reading\nlet go to open"
    : "OPEN BUZZERS";
}

// Pointer events cover fingers and mice. pointerup is a real release (touchend);
// pointercancel is the browser or phone taking the touch away (touchcancel), e.g. an
// incoming call: that must NOT open the buzzers.
openButton.addEventListener("pointerdown", (event) => {
  if (mode !== "hold") return;
  openButton.setPointerCapture(event.pointerId); // keep the touch even if it drifts
  hold = { disconnects };
  openButton.classList.add("holding");
  openButton.textContent = "Let go to open";
});

// Tap mode: an ordinary click (a press and release on the button itself).
openButton.addEventListener("click", () => {
  if (mode === "tap") send({ type: "open_buzzing" });
});

openButton.addEventListener("pointerup", () => {
  if (mode !== "hold" || !hold) return;
  // Only open if the connection never dropped during the hold.
  const ok = hold.disconnects === disconnects && link.conn?.connected;
  cancelHold();
  if (ok) send({ type: "open_buzzing" });
  else showToast("Connection dropped while holding: buzzers stay closed. Try again.");
});

openButton.addEventListener("pointercancel", () => {
  if (hold) showToast("Hold cancelled: buzzers stay closed.");
  cancelHold();
});

function cancelHold() {
  hold = null;
  openButton.classList.remove("holding");
  setUpOpenButton();
}

// Long-pressing must not open the phone's "copy / save image" menu.
document.addEventListener("contextmenu", (event) => event.preventDefault());

// ---------------------------------------------------------------------------
// Other buttons
// ---------------------------------------------------------------------------

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (button) send({ type: button.dataset.action });
});

for (const button of document.querySelectorAll(".undo-btn")) {
  button.addEventListener("click", () => {
    // Undo is small and in a corner, but ask first: a stray tap mid-game would hurt.
    if (state?.undo_label && confirm(`Undo "${state.undo_label}"?`)) send({ type: "undo" });
  });
}

let toastTimer = null;
function showToast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3500);
}

link.start();
keepScreenAwake();
