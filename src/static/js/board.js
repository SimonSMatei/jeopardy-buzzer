// The TV screen. It never decides anything itself: it draws whatever state the server
// sends. Keys 1-6 work as buzzers for teams 1-6 (same rules as the phones).
// M mutes and unmutes the sounds; F goes full screen.

import { Connection } from "./connection.js";
import { applyTheme } from "./theme.js";
import { play, setMuted, unlockSound } from "./sounds.js";
import { keepScreenAwake } from "./wake.js";

const $ = (id) => document.getElementById(id);

let soundsOn = true; // config.json "sounds"; M toggles it during the game

const conn = new Connection(() => ({ type: "hello", role: "board" }), {
  onWelcome: (msg) => {
    applyTheme(msg.theme);
    soundsOn = msg.sounds !== false;
    showMuted();
  },
  onState: (state) => {
    playSoundsFor(previous, state);
    previous = state;
    render(state);
  },
});

// ---------------------------------------------------------------------------
// Sounds: worked out by comparing the new state with the one before it
// ---------------------------------------------------------------------------

let previous = null; // the last state (null after loading: no sounds for old news)

function playSoundsFor(before, now) {
  if (!before) return;
  const sameClue = before.clue && now.clue
    && before.clue.category_index === now.clue.category_index
    && before.clue.row === now.clue.row;
  // A real buzz goes from "open" to "answering" with nobody new on the wrong list. Undo
  // can make the same move (undoing a Wrong), but it also takes a team OFF that list,
  // so it doesn't replay the buzz.
  const buzzed = before.phase === "open" && now.phase === "answering"
    && now.wrong_teams.length === before.wrong_teams.length;
  if (buzzed) play("buzz");
  else if (now.result && !before.result) play("correct");
  else if (sameClue && now.wrong_teams.length > before.wrong_teams.length) play("wrong");
}

function showMuted() {
  setMuted(!soundsOn);
  $("muted-badge").classList.toggle("hidden", soundsOn);
}

// ---------------------------------------------------------------------------
// Drawing the state
// ---------------------------------------------------------------------------

let lastBuzzKey = null; // to flash the banner only when a NEW buzz arrives

function render(state) {
  $("game-title").textContent = state.title;
  document.title = `${state.title} - Board`;
  renderScores(state);

  switch (state.phase) {
    case "setup":
      showView("view-message");
      break;
    case "board":
      renderGrid(state);
      showView("view-grid");
      break;
    default: // clue, open, answering, revealed
      renderClue(state);
      showView("view-clue");
  }
}

function showView(id) {
  for (const view of document.querySelectorAll(".view")) {
    view.classList.toggle("active", view.id === id);
  }
  if (id === "view-clue") fitClueText(); // needs to be visible to measure
}

function renderGrid(state) {
  const grid = $("grid");
  grid.style.gridTemplateColumns = `repeat(${state.categories.length}, 1fr)`;
  grid.replaceChildren();

  // Header row: category names.
  for (const category of state.categories) {
    grid.append(cell("category", category.name));
  }
  // Then one row per value; a used clue becomes an empty dark cell.
  state.values.forEach((value, row) => {
    for (const category of state.categories) {
      const used = category.used[row];
      grid.append(cell(used ? "value used" : "value", String(value)));
    }
  });
}

function cell(classes, text) {
  const div = document.createElement("div");
  div.className = `cell ${classes}`;
  div.textContent = text;
  return div;
}

function renderClue(state) {
  const clue = state.clue;
  const view = $("view-clue");
  $("clue-category").textContent = clue.category;
  $("clue-value").textContent = clue.value;
  $("clue-text").textContent = clue.text;
  $("clue-answer").textContent = clue.answer || "";

  view.classList.toggle("buzz-open", state.phase === "open");
  view.classList.toggle("revealed", state.phase === "revealed");
  view.classList.toggle("answering", state.phase === "answering");

  // After Correct: who got it, and the points, under the answer.
  const winner = state.result && state.teams.find((t) => t.number === state.result.team);
  view.classList.toggle("has-result", Boolean(winner));
  if (winner) {
    $("result-banner").style.setProperty("--team-color", winner.color);
    $("result-banner").textContent = `${winner.name} +${state.result.points}`;
  }
  // The banner / answer / "BUZZ IN!" take space below the clue, so re-fit the text.
  fitClueText();

  if (state.phase === "answering") {
    showBanner(state);
  } else {
    stopTimer();
  }
}

function renderScores(state) {
  const strip = $("scores");
  strip.replaceChildren();
  // Dim teams that answered wrong, but only while the clue is still being played.
  const inClue = ["clue", "open", "answering"].includes(state.phase);

  for (const team of state.teams) {
    const box = document.createElement("div");
    box.className = "score";
    box.style.setProperty("--team-color", team.color);
    if (team.number === state.buzzed_team) box.classList.add("buzzed");
    if (inClue && state.wrong_teams.includes(team.number)) box.classList.add("locked");

    const name = document.createElement("div");
    name.className = "name";
    name.textContent = team.name;

    const points = document.createElement("div");
    points.className = team.score < 0 ? "points negative" : "points";
    points.textContent = team.score;

    box.append(name, points);
    strip.append(box);
  }
}

// ---------------------------------------------------------------------------
// Buzz banner and answer timer
// ---------------------------------------------------------------------------

let timer = null; // { deadline, total } while a team is answering
let timeUpPlayedFor = null; // the buzz the time's-up beeps were played for (only once)

function showBanner(state) {
  const team = state.teams.find((t) => t.number === state.buzzed_team);
  const banner = $("buzz-banner");
  banner.style.setProperty("--team-color", team.color);
  $("banner-name").textContent = team.name;

  // Flash only for a new buzz, not when an unrelated update (e.g. a score fix) arrives.
  const key = `${state.clue.category_index}-${state.clue.row}-${team.number}-${state.wrong_teams.length}`;
  if (key !== lastBuzzKey) {
    lastBuzzKey = key;
    banner.classList.remove("flash");
    void banner.offsetWidth; // forces the browser to notice, so the animation restarts
    banner.classList.add("flash");
  }

  // The server says how long the flash pause still lasts and how many seconds are left
  // after it; count down from there locally. During the pause, left > total, so the
  // bar stays full and the number stays at the full time.
  const alreadyTicking = timer !== null;
  timer = {
    total: state.answer_seconds,
    deadline: performance.now()
      + (state.answer_grace_left + state.answer_seconds_left) * 1000,
  };
  if (!alreadyTicking) requestAnimationFrame(tick); // only ever one countdown loop
}

function tick() {
  if (!timer) return;
  const left = Math.max(0, (timer.deadline - performance.now()) / 1000);
  const shown = Math.min(left, timer.total); // full until the flash pause ends
  $("timer-bar").style.width = `${(shown / timer.total) * 100}%`;
  $("timer-text").textContent = left > 0 ? Math.ceil(shown) : "TIME!";
  $("buzz-banner").classList.toggle("time-up", left === 0);
  if (left === 0 && timeUpPlayedFor !== lastBuzzKey) {
    timeUpPlayedFor = lastBuzzKey;
    play("timeUp");
  }
  // Keep going until time is up; the loop also stops when stopTimer() clears timer.
  if (left > 0) requestAnimationFrame(tick);
  else timer = null;
}

function stopTimer() {
  timer = null;
  lastBuzzKey = null;
  $("buzz-banner").classList.remove("time-up", "flash");
}

// ---------------------------------------------------------------------------
// Making long clues fit: start big, shrink until nothing overflows.
// ---------------------------------------------------------------------------

function fitClueText() {
  const box = $("clue-text");
  if (!box.offsetParent) return; // not visible yet
  let size = Math.min(window.innerWidth * 0.06, window.innerHeight * 0.11);
  const smallest = window.innerWidth * 0.022;
  box.style.fontSize = `${size}px`;
  while ((box.scrollHeight > box.clientHeight || box.scrollWidth > box.clientWidth)
         && size > smallest) {
    size *= 0.92;
    box.style.fontSize = `${size}px`;
  }
}
window.addEventListener("resize", fitClueText);

// ---------------------------------------------------------------------------
// Start overlay (full screen) and keyboard buzzers
// ---------------------------------------------------------------------------

// /board?autostart skips the overlay (handy for testing; no full screen though).
if (new URLSearchParams(location.search).has("autostart")) {
  $("start-overlay").classList.add("hidden");
}

keepScreenAwake(); // works for the TV board when it's opened as http://localhost

$("start-overlay").addEventListener("click", () => {
  unlockSound();
  $("start-overlay").classList.add("hidden");
  document.documentElement.requestFullscreen?.().catch(() => {});
});

document.addEventListener("keydown", (event) => {
  if (event.repeat) return; // holding a key down sends repeats; one press = one buzz
  unlockSound(); // any key also counts as "the user allowed sound" (e.g. with ?autostart)
  if (event.key >= "1" && event.key <= "6") {
    conn.send({ type: "buzz", team: Number(event.key) });
  } else if (event.key === "m") {
    soundsOn = !soundsOn;
    showMuted();
  } else if (event.key === "f") {
    document.documentElement.requestFullscreen?.().catch(() => {});
  }
});
