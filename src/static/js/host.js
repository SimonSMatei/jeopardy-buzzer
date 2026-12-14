// Host controls. Like the board, this page decides nothing itself: buttons send actions
// to the server, and the page redraws from the state the server sends back. The server
// also checks the PIN and refuses actions that don't fit the moment.

import { HostLink } from "./host-link.js";
import { applyTheme } from "./theme.js";

const $ = (id) => document.getElementById(id);

let state = null;  // the latest state from the server
let connections = null;  // the latest connection report (who's connected, pings)

// ---------------------------------------------------------------------------
// Connecting with the PIN (shared with the phone remote: see host-link.js)
// ---------------------------------------------------------------------------

const link = new HostLink({
  onWelcome: (msg) => applyTheme(msg.theme, { snow: false }),
  onState: render,
  onError: showToast,
  onConnections: (report) => {
    connections = report;
    renderConnections();
  },
  onNeedPin: (problem) => {
    $("pin-input").value = "";
    $("pin-error").textContent = problem;
    showScreen("pin-screen");
    $("pin-input").focus();
  },
});

$("pin-form").addEventListener("submit", (event) => {
  event.preventDefault(); // stop the browser reloading the page
  $("pin-error").textContent = "";
  link.login($("pin-input").value);
});

function send(msg) {
  link.send(msg);
}

// ---------------------------------------------------------------------------
// Drawing the state
// ---------------------------------------------------------------------------

function showScreen(id) {
  for (const screen of document.querySelectorAll(".screen")) {
    screen.classList.toggle("active", screen.id === id);
  }
}

function render(newState) {
  state = newState;
  document.title = `${state.title} - Host`;
  if (state.phase === "setup") {
    renderSetup();
    showScreen("setup-screen");
  } else {
    renderGame();
    showScreen("game-screen");
  }
}

// ---- Setup screen ------------------------------------------------------------

let typedNames = null; // what the host has typed so far (kept when the count changes)

function renderSetup() {
  $("setup-title").textContent = state.title;
  if (typedNames === null) {
    // Start from the previous game's names (after a reset), minus default color names.
    typedNames = state.team_colors.map((color, i) => {
      const name = state.teams[i]?.name ?? "";
      return name === color.name ? "" : name;
    });
    const count = state.teams.length || 5;
    document.querySelector(`#team-count input[value="${count}"]`).checked = true;
  }
  drawNameRows();
}

function teamCount() {
  return Number(document.querySelector("#team-count input:checked").value);
}

function drawNameRows() {
  const rows = $("team-names");
  rows.replaceChildren();
  for (let i = 0; i < teamCount(); i++) {
    const color = state.team_colors[i];
    const row = document.createElement("label");
    row.className = "name-row";
    const swatch = document.createElement("span");
    swatch.className = "swatch";
    swatch.style.setProperty("--team-color", color.color);
    const input = document.createElement("input");
    input.placeholder = color.name;
    input.maxLength = 24;
    input.value = typedNames[i];
    input.addEventListener("input", () => { typedNames[i] = input.value; });
    row.append(swatch, input);
    rows.append(row);
  }
}

$("team-count").addEventListener("change", drawNameRows);

$("setup-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const count = teamCount();
  send({ type: "setup", team_count: count, names: typedNames.slice(0, count) });
  typedNames = null; // next time setup shows (after a reset), start from the teams again
});

// ---- Game screen --------------------------------------------------------------

function renderGame() {
  $("game-title").textContent = state.title;
  renderMiniGrid();
  renderClue();
  renderButtons();
  renderScores();
}

function renderMiniGrid() {
  const grid = $("mini-grid");
  grid.style.gridTemplateColumns = `repeat(${state.categories.length}, 1fr)`;
  grid.replaceChildren();
  for (const category of state.categories) {
    const head = document.createElement("div");
    head.className = "cat";
    head.textContent = category.name;
    grid.append(head);
  }
  const canPick = ["board", "revealed"].includes(state.phase);
  state.values.forEach((value, row) => {
    state.categories.forEach((category, ci) => {
      const button = document.createElement("button");
      button.textContent = value;
      const used = category.used[row];
      const current = state.clue && state.clue.category_index === ci && state.clue.row === row;
      if (used) button.classList.add("used");
      if (current) button.classList.add("current");
      button.disabled = used || !canPick;
      button.addEventListener("click", () => send({ type: "select_clue", category: ci, row }));
      grid.append(button);
    });
  });
}

function renderClue() {
  const clue = state.clue;
  $("clue-info").classList.toggle("empty", !clue);
  if (clue) {
    $("c-category").textContent = clue.category;
    $("c-value").textContent = clue.value;
    $("c-text").textContent = clue.text;
    $("c-answer").textContent = clue.answer;
  }
  renderStatus();
}

function teamByNumber(number) {
  return state.teams.find((t) => t.number === number);
}

function renderStatus() {
  const status = $("status");
  status.className = "";
  status.replaceChildren();
  const say = (text) => status.append(text);
  const chip = (team) => {
    const span = document.createElement("span");
    span.className = "chip";
    span.style.setProperty("--team-color", team.color);
    span.textContent = team.name;
    status.append(span);
  };

  switch (state.phase) {
    case "board":
      say("Pick a clue from the grid.");
      break;
    case "clue": {
      const everyoneTried = state.wrong_teams.length === state.teams.length;
      say(everyoneTried
        ? "Every team has answered. Press R to reveal the answer."
        : "Read the clue aloud, then press Space to open the buzzers.");
      break;
    }
    case "open":
      status.classList.add("open");
      say("Buzzers are OPEN, waiting for a team…");
      break;
    case "answering":
      chip(teamByNumber(state.buzzed_team));
      say(" is answering ");
      status.append(timerText);
      break;
    case "revealed":
      if (state.result) {
        chip(teamByNumber(state.result.team));
        say(` got it! +${state.result.points}. Pick the next clue or press Esc.`);
      } else {
        say("Answer shown on the TV. Pick the next clue or press Esc.");
      }
      break;
  }
  updateTimer();
}

// Which buttons make sense right now (the server checks again anyway).
const ENABLED_IN = {
  open_buzzing: ["clue"],
  correct: ["answering"],
  wrong: ["answering"],
  reveal_answer: ["clue", "open"],
  back_to_board: ["clue", "open", "revealed"],
};

function renderButtons() {
  for (const button of document.querySelectorAll("#actions [data-action]")) {
    const action = button.dataset.action;
    button.disabled = action === "undo"
      ? !state.can_undo
      : !ENABLED_IN[action].includes(state.phase);
  }
  const undo = $("undo-btn");
  undo.replaceChildren(state.undo_label ? `Undo: ${state.undo_label}` : "Undo");
  const key = document.createElement("kbd");
  key.textContent = "U";
  undo.append(key);
}

function renderScores() {
  const panel = $("team-scores");
  panel.replaceChildren();
  const inClue = ["clue", "open", "answering"].includes(state.phase);
  for (const team of state.teams) {
    const box = document.createElement("div");
    box.className = "team-score";
    box.style.setProperty("--team-color", team.color);
    if (team.number === state.buzzed_team) box.classList.add("buzzed");
    if (inClue && state.wrong_teams.includes(team.number)) box.classList.add("locked");

    const name = document.createElement("div");
    name.className = "name";
    name.textContent = `${team.number}. ${team.name}`;
    const points = document.createElement("div");
    points.className = team.score < 0 ? "points negative" : "points";
    points.textContent = team.score;

    const fix = document.createElement("div");
    fix.className = "fix";
    for (const sign of [-1, 1]) {
      const button = document.createElement("button");
      button.textContent = sign < 0 ? "−" : "+";
      button.title = sign < 0 ? "Take points off" : "Add points";
      button.addEventListener("click", () => adjust(team, sign));
      fix.append(button);
    }
    const conn = document.createElement("div");
    conn.className = "conn";
    conn.dataset.team = team.number;

    box.append(name, points, conn, fix);
    panel.append(box);
  }
  renderConnections();
}

// Each team card shows its device: connected or not, and its ping (yellow over 100 ms,
// red over 250 ms). "switched" means another device took over that team.
function renderConnections() {
  if (!connections || !state) return;
  for (const line of document.querySelectorAll(".team-score .conn")) {
    const info = connections.teams.find((t) => t.team === Number(line.dataset.team));
    let text = "No device";
    let level = "off";
    if (info?.connected) {
      const ms = info.ping_ms;
      text = ms === null ? "Connected" : `${Math.round(ms)} ms`;
      level = ms === null || ms <= 100 ? "ok" : ms <= 250 ? "slow" : "bad";
    }
    if (info?.takeovers) text += ` · switched ×${info.takeovers}`;
    line.textContent = `● ${text}`;
    line.className = `conn ${level}`;
  }
  const playing = state.teams.length;
  const online = connections.teams.filter(
    (t) => t.connected && t.team <= playing).length;
  $("conn-summary").textContent =
    `Buzzers ${online}/${playing} · Host devices ${connections.hosts.length} · Boards ${connections.boards}`;
}

function adjust(team, sign) {
  const amount = Math.round(Number($("adjust-amount").value));
  if (!amount || amount < 0) {
    showToast("Enter a number of points above 0 in “Fix scores by”.");
    return;
  }
  send({ type: "adjust_score", team: team.number, amount: sign * amount });
}

// ---- Answer timer (same timing as the board) ------------------------------------

const timerText = document.createElement("span");
let deadline = null;

function updateTimer() {
  if (state.phase !== "answering") {
    deadline = null;
    return;
  }
  deadline = performance.now()
    + (state.answer_grace_left + state.answer_seconds_left) * 1000;
}

setInterval(() => {
  if (deadline === null) return;
  const left = Math.max(0, (deadline - performance.now()) / 1000);
  timerText.textContent = left > 0
    ? `(${Math.ceil(Math.min(left, state.answer_seconds))}s)`
    : "(TIME!)";
  $("status").classList.toggle("time-up", left === 0);
}, 100);

// ---------------------------------------------------------------------------
// Buttons, keyboard shortcuts, reset
// ---------------------------------------------------------------------------

for (const button of document.querySelectorAll("#actions [data-action]")) {
  button.addEventListener("click", () => send({ type: button.dataset.action }));
}

// After any button is clicked, take the keyboard focus off it. Otherwise pressing
// Space (= Open buzzers) would also "click" whichever button was clicked last.
document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button && button.type !== "submit") button.blur();
});

const SHORTCUTS = {
  " ": "open_buzzing",
  c: "correct",
  w: "wrong",
  r: "reveal_answer",
  Escape: "back_to_board",
  u: "undo",
};

document.addEventListener("keydown", (event) => {
  if (!state || state.phase === "setup") return;
  if (event.target.tagName === "INPUT") {
    if (event.key === "Escape") event.target.blur(); // Esc leaves the box
    return; // typing a number, not a shortcut
  }
  if (event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;

  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
  if (key >= "1" && key <= "6") {
    send({ type: "buzz", team: Number(key) }); // keyboard buzzers
  } else if (SHORTCUTS[key]) {
    event.preventDefault(); // e.g. stop Space scrolling the page
    send({ type: SHORTCUTS[key] });
  }
});

$("reset-btn").addEventListener("click", () => {
  if (confirm("Reset the game? All scores and played clues will be wiped. This can't be undone.")) {
    send({ type: "reset" });
  }
});

// ---------------------------------------------------------------------------
// Error messages
// ---------------------------------------------------------------------------

let toastTimer = null;
function showToast(message) {
  $("toast").textContent = message;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 3500);
}

link.start();
