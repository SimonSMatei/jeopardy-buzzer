# Jeopardy Buzzer App - Spec

A local web app for running Bible & Christmas Jeopardy at a church youth Christmas party.
The goal is to end arguments over who buzzed first and over scoring: the app decides who
buzzed first, and only the host can change scores.

- Event: December 19. Must be finished and tested by December 12.
- Teams: 4 to 6 teams (the host picks the number at game setup), about 4 players each.
  One buzzer device per team: phones or tablets set up beforehand on volunteer devices.
- Built to be reusable for future events, not just this party.
- Runs entirely on one Windows laptop (Python 3.14) on a local network. No internet needed.
- The laptop drives a TV over HDMI as an extended display: `/board` goes full-screen on
  the TV, `/host` stays on the laptop screen.

## Tech stack

- Backend: Python 3, FastAPI + uvicorn, WebSockets for all real-time communication.
- Frontend: plain HTML, CSS and vanilla JavaScript (no build step, no frameworks).
- Data: questions in a JSON file; game state saved to a JSON file after every change.
- Run with one command, e.g. `python run.py`, which serves on `0.0.0.0:8000`
  and prints the laptop's local IP address and the team buzzer URLs.

## Teams and colors

- Team colors, in this order: Blue, Red, Yellow, Green, Purple, Orange.
  Team N always gets color N, so a 4-team game uses Blue, Red, Yellow, Green.
- Game setup screen on `/host` (before the first clue): choose 4, 5 or 6 teams and
  edit team names (default names are the color names). Changing this resets scores.
- One device per team: if a second device opens the same team's buzzer page, the newest
  connection takes over and the host's connection panel shows that it happened.

## Look and feel

- Our own game-show style (not a copy of the TV show), with free open-licensed fonts
  served locally: Anton (values, headings), Libre Franklin (clue text) and Mountains of
  Christmas (titles, Christmas theme only). License files sit next to the fonts.
- Two themes: "christmas" (deep green, gold, red accents, light snowfall) and "classic"
  (deep blue and gold). The server picks Christmas automatically in December and classic
  the rest of the year; `config.json` can force one. Add `?theme=christmas`
  or `?theme=classic` to any page's address to preview a theme.
- Board: scores in a strip along the bottom, each team shown with its name and color.
- Buzz moment: a banner in the team's color appears below the clue (the clue stays
  readable), flashes twice, then stays solid with a countdown bar. The countdown only
  starts after the flashes (a 1.2 s pause, also used by the server and the remote), so
  everyone sees who buzzed and the team gets its full answer time. At zero it shows
  "TIME!". The scoreboard also highlights the team that buzzed and dims teams that
  already answered wrong.

## Pages

### 1. `/board` - TV screen
- Jeopardy grid: 5-6 categories x 5 values (100-500). Used clues are greyed out.
- Scoreboard with every team's name, color and score, always visible.
- A one-time "Click to start" overlay so the browser allows sound to play.
- When a clue is selected: full-screen clue text.
- When a team buzzes in: big banner with the team name and color, plus a sound.
- Shows a simple countdown timer while a team answers (length configurable, default 6 s).
- Sounds (made by the browser with Web Audio, so no sound files and no copyright
  questions): a rising arpeggio when a team buzzes in, a bell for Correct, a low buzzer
  for Wrong, three beeps when the answer timer runs out. Undo plays nothing. M mutes and
  unmutes during the game ("Sound off" shows in the corner); `"sounds": false` in
  `config.json` starts muted. Sound starts working after the "Click to start" click.
- At the start of the game: a QR code for each team that opens that team's buzzer page.

### 2. `/host` - host controls (laptop or the host's phone)
- Pick a clue from the grid. The host sees the clue AND the answer; the board shows only the clue.
- "Open buzzing" button. Buzzing is closed until the host presses it (after reading the clue aloud).
- When a team buzzes: shows which team, with "Correct" and "Wrong" buttons.
  - Correct: add the clue value to that team, close the clue, and show the answer on
    the board with "TEAM NAME +value" in the team's color.
  - Wrong: subtract the value (configurable on/off, default ON), lock that team out
    for this clue, and reopen buzzing for the remaining teams. The answer stays hidden.
- "Reveal answer" button (key R), when no team is answering: shows the answer on the
  board and closes the clue without scoring. So the room always sees the answer before
  the game moves on.
- After an answer is shown, the host picks the next clue straight from the grid, or
  presses Esc to go back to the board.
- "Undo" button (multi-level), labelled with what it will undo, e.g.
  "Undo: Correct: Shepherds +300".
- Manual score fixes: a "Fix scores by" amount (default 100) and -/+ buttons per team.
- `/host?pin=1234` logs straight in (for a QR code later); the PIN is then removed from
  the address bar.
- Connection panel: each team's status (connected / disconnected) and ping in ms,
  updated every few seconds. Highlight pings over 100 ms in yellow and over 250 ms in red.
- "Reset game" with a confirmation step.

### 3. `/remote` - host's phone remote
A phone page the host holds while reading clues, so they don't have to stand at the laptop.
It runs the whole game: the laptop is only needed for setup and as a backup.
- A phone-sized clue picker (grid) for choosing clues, so the host never has to walk
  back to the laptop.
- The screen shows one thing at a time: the clue picker (with the last answer and who
  got it) between clues; the clue, answer and big button while a clue is up; "waiting
  for a team" while buzzers are open; the team, countdown and big Correct / Wrong
  buttons while a team answers. Undo sits in a corner and asks before undoing.
- One big "OPEN BUZZERS" button that controls when teams can buzz. Two modes, chosen in
  config.json (add `?mode=hold` or `?mode=tap` to the address to try one):
  - **Tap mode (default):** tap once after finishing the clue to open buzzing.
  - **Hold mode:** hold the button while reading; buzzing opens on release.
    Buzzing must only open on a real release (`touchend`), never on `touchcancel`
    or if the phone loses connection mid-hold. If the remote disconnects, buzzing stays closed.
- Below the big button: "Correct", "Wrong", "Undo" and "Reveal answer" buttons, plus the
  current clue and its answer, shown the whole time a clue is up so the host can judge
  answers (only the host sees the answer).
- Shows which team buzzed in, with their color, so the host can call on them.
- Same reconnect and connected/disconnected indicator as the team buzzers.
- Vibrates when a team buzzes in (Android only; iPhones can't vibrate from a web page,
  so the screen also flashes the team's color).
- The `/host` page on the laptop keeps all the same controls as an override, in case the
  host's phone dies. Both stay in sync.

### 4. `/buzz?team=N` - team buzzer page (phones/tablets, N = 1-6)
- One huge button filling most of the screen, in the team's color, with the team name.
- Button states, clearly visible:
  - Waiting (buzzing closed): grey, "Wait..."
  - Open: bright team color, "BUZZ!"
  - You buzzed first: flashing, "You're in!"
  - Someone else got it / you're locked out: dim, shows who buzzed.
- Big CONNECTED / DISCONNECTED indicator. Auto-reconnect with no page refresh needed.
- Keep the screen awake. The Screen Wake Lock API only works over HTTPS, and phones load
  the page over plain `http://`, so use a fallback (a tiny muted looping video) and also
  set the volunteer devices' screen timeout to the maximum during setup.
- Responds on touchstart (not click) for the lowest delay. Vibrate on buzz if supported
  (Android only).
- Must work in mobile Chrome and Safari.

## Buzzing rules (the important part)

- The server is the only judge of who was first: the first valid buzz message it
  receives after buzzing opens wins. Use a lock so two near-simultaneous buzzes can't both win.
- Every buzz after the first is ignored until the host acts (Correct / Wrong / close clue).
- Early-buzz penalty: if a team presses while buzzing is closed during a clue (while the
  host reads it, or while another team is answering), that team is locked out for 0.5 s
  from that press (configurable; 0 disables it). Pressing early again restarts the 0.5 s,
  so mashing hurts, but one accidental touch well before buzzing opens costs nothing.
  No points are taken off.
  The penalty never carries over to the next clue.
- Scores may go negative (as in real Jeopardy).
- Undo puts the whole game back to just before the last scoring action (Correct, Wrong,
  Reveal answer, manual adjust). Undoing a mistaken "Correct" returns to that clue with
  the same team answering, so the host can press "Wrong" instead.
- The answer timer is only a countdown: running out doesn't mark the answer wrong; the
  host decides. When it hits zero, the board shows it and the host's `/remote` phone
  turns red, so the host notices even when not looking at the TV.
- A team that answered wrong can't buzz again on the same clue.
- Log every buzz (team, server timestamp, accepted or ignored) to a file, so any
  dispute can be checked afterwards.

## Keyboard input (testing and backup buzzers)

- Keys 1-6 act as buzzers for teams 1-6 (same rules as phones) on both `/host` and
  `/board`. Only the focused window receives keys, and with the TV as a second screen
  the focused window will normally be `/host`, so the keys must work there.
- This allows testing without phones, and lets USB/Arduino keyboard buzzers be
  plugged in later as a backup with no code changes.
- Host keyboard shortcuts on `/host`: Space = open buzzing, C = correct, W = wrong,
  R = reveal answer, U = undo, Esc = back to the grid.

## Questions file (`questions.json`)

```json
{
  "title": "Christmas Jeopardy",
  "categories": [
    {
      "name": "Birth of Jesus",
      "clues": [
        { "value": 100, "clue": "The town where Jesus was born", "answer": "Bethlehem" },
        { "value": 200, "clue": "...", "answer": "..." }
      ]
    }
  ],
  "final": { "category": "...", "clue": "...", "answer": "..." }
}
```

- Loaded automatically at startup. Validate it and print clear errors (missing values,
  wrong count, etc.).
- `final` is optional.
- Each clue may have an optional `"seconds"` field to give more answer time for that
  clue, e.g. `{ "value": 500, "clue": "...", "answer": "...", "seconds": 20 }`.
  Without it, the default from `config.json` is used.
- Point values are free to choose (e.g. 200-1000), but every category must use the same
  values so the grid rows line up. Errors name the categories that differ from the majority.
- Upload from the browser (for less technical hosts): the server always starts, even with
  a missing or broken `questions.json`. Until valid questions are loaded, the `/host`
  setup screen shows an upload box and lists any problems on the page. A valid upload is
  saved as `questions.json`. A "Use sample questions" button loads
  `questions.example.json`; there is no silent fallback to the samples.
  (Until this is built, `run.py` stops with a clear message if the file is missing.)
- The real `questions.json` is kept out of git so players can't look up the answers.
- The validation code lives in its own module so a separate question-builder script
  can reuse it to check the files it produces.

## Config (`config.json`)

Optional: without it, every setting uses its default. Copy `config.example.json` (which
lists every setting with its default) to `config.json` and change what you need. It's
kept out of git because it can hold the PIN. The server checks it at startup and lists
every problem at once (e.g. a misspelled setting) instead of starting with a wrong value.

| Setting | Default | |
|---|---|---|
| `pin` | `null` | 4-8 digits in quotes, e.g. `"2412"`; `null` = random PIN each start |
| `theme` | `"auto"` | `"auto"` (Christmas in December), `"christmas"` or `"classic"` |
| `remote_mode` | `"tap"` | `"tap"` or `"hold"` to open buzzers on the phone remote |
| `sounds` | `true` | sounds on the TV board |
| `answer_seconds` | `6` | answer timer; a clue's own `seconds` overrides it |
| `deduct_on_wrong` | `true` | take points off for a wrong answer |
| `early_penalty_seconds` | `0.5` | early-buzz penalty; 0 turns it off |

Keys starting with `_` (like `"_comment"`) are notes and ignored. Default team count and
names stay on the setup screen for now.

## Host PIN

- `/host` and `/remote` ask for a short host PIN before showing any controls, so players
  on the same Wi-Fi can't open them and change scores.
- The PIN is set in `config.json`. If none is set, the server makes up a random 4-digit
  PIN at startup and prints it in the terminal.
- Once entered, the browser remembers it (so reconnecting or reloading doesn't ask again).
- The server checks the PIN on every host action (scoring, opening buzzers, uploads), not
  just on the page: hiding the buttons alone wouldn't stop someone sending the messages.
- Team buzzer pages and `/board` need no PIN.

## Reliability

- Save the full game state to `state.json` after every change (teams, scores, played
  clues, the clue on screen, and the undo history). It's written to a temporary file and
  then swapped in, so a power cut mid-save can't leave half a file.
- On startup, if `state.json` exists, the game carries on where it left off; the server
  window says so ("carrying on the saved game (5 teams, 12 clues played)"). Pages
  reconnect by themselves, and a team that was answering gets a fresh answer timer.
  "Reset game" on the host page starts a new game (and is saved too).
- A save that doesn't fit (the questions file now has a different number of clues, or
  the file is damaged) isn't used: it's renamed to `state.old.json` and a new game
  starts. Fixing a typo in a clue keeps the save usable.
- Phones that reconnect get the current state immediately.
- The server pings every page every 2 s. A page silent for 6 s is dropped (it may only
  look connected, e.g. after a phone slept); pages treat 7 s without a message as a dead
  connection and reconnect. Pages also check their connection the moment they come back
  on screen.
- No external CDNs: every asset (JS, fonts, sounds, QR code generation) is served
  locally so the app works with no internet.

## Venue checklist (before December 12)

- Allow Python through Windows Firewall on private networks (port 8000).
- Check that the venue Wi-Fi lets devices reach each other: some networks use "client
  isolation", which blocks this. Backup plan: a travel router or a phone hotspot.
- Set the laptop to never sleep, and set up the TV as an extended display.
- On every buzzer device and the host's phone, set the screen timeout to the longest
  option (iPhone/iPad: Settings > Display & Brightness > Auto-Lock > Never; Android:
  Settings > Display > Screen timeout). Browsers only let a page keep the screen on over
  https, which our local pages don't use. A phone that does lock reconnects within a
  second of being unlocked.
- Run a full test game at the venue if possible.

## Out of scope for the first version

- Daily Doubles and Final Jeopardy wagering (nice-to-have after everything else works).
- Accounts, a database, cloud hosting.

## Build milestones (build and test in this order, commit after each)

1. Server + `/board` + `/host` with keyboard buzzers 1-6, game setup (4-6 teams),
   scoring, undo, questions loading. Split into small reviewed steps:
   1. Project skeleton (done)
   2. Load and check questions (done)
   3. Game logic in plain Python, with tests (done)
   4. WebSocket hub (done)
   5. `/board` page (done)
   6. `/host` page (laptop): setup screen, host PIN, scoring, keyboard shortcuts (done)
   7. `/remote` page (host's phone), moved up from milestone 2 because it matters most
      for the venue test on December 12 (done)
   8. Questions upload on the `/host` setup screen (was "6b")
   9. End-to-end test game, then commit
2. `/buzz` team phone pages: lockout rules, connection status, reconnect, ping display,
   newest device takes over a team. (Done; venue test on December 12 passed.)
3. Saving and restoring state, `config.json`, sound effects (done December 14). Next:
   Final Jeopardy and Daily Doubles, played like the TV show. Later if time allows: QR
   codes, the buzz log, questions upload.
4. Polish and a full test game with 5 real phones. Optional: Daily Double / Final Jeopardy.
5. Easy setup for non-coders (after the event deadline is safe):
   - Move all dependencies into `pyproject.toml` (with a "dev" group for test tools),
     replacing the requirements files.
   - A double-click `start.bat` that uses uv: if uv is missing it downloads it (no admin
     rights needed), then `uv run run.py` downloads Python if needed, creates the virtual
     environment, installs the dependencies and starts the server. Later runs start in
     seconds and work offline.
   - It opens the host page in the browser and keeps the window open with the PIN shown.
   - Short instructions: run it once at home with internet; click "More info, Run anyway"
     if Windows warns about the file; tick "Private networks" when the firewall asks.
