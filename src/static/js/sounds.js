// Game sounds for the TV board, made by the browser itself (Web Audio): no sound files,
// so nothing to download and no copyright questions.
//
// Browsers only allow sound after someone clicks or presses a key on the page, so the
// board's "Click to start" overlay calls unlockSound().

let audio = null;   // the AudioContext: created on the first click
let volume = null;  // master volume for every sound
let muted = false;

export function unlockSound() {
  if (!audio) {
    audio = new AudioContext();
    volume = audio.createGain();
    volume.gain.value = 0.5;
    volume.connect(audio.destination);
  }
  audio.resume();
}

export function setMuted(value) {
  muted = value;
}

// One note: wave shape, pitch (Hz), when it starts (s from now), how long it lasts (s).
// It fades in and out quickly so it doesn't click.
function note(type, freq, start, length, loudness = 0.6, endFreq = freq) {
  const t = audio.currentTime + start;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, t);
  if (endFreq !== freq) osc.frequency.exponentialRampToValueAtTime(endFreq, t + length);
  gain.gain.setValueAtTime(0, t);
  gain.gain.linearRampToValueAtTime(loudness, t + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.001, t + length);
  osc.connect(gain).connect(volume);
  osc.start(t);
  osc.stop(t + length + 0.05);
}

const SOUNDS = {
  // A team got in: a quick bright rising arpeggio.
  buzz() {
    [784, 988, 1175, 1568].forEach((f, i) => note("square", f, i * 0.06, 0.12, 0.3));
  },
  // Correct: a two-note bell.
  correct() {
    note("sine", 1047, 0, 0.5);
    note("sine", 1568, 0.14, 0.9);
    note("triangle", 2093, 0.14, 0.6, 0.15);
  },
  // Wrong: a low buzzer (two slightly out-of-tune notes sound rough on purpose).
  wrong() {
    note("sawtooth", 110, 0, 0.55, 0.35);
    note("sawtooth", 116, 0, 0.55, 0.35);
  },
  // The answer timer ran out: three short beeps.
  timeUp() {
    for (let i = 0; i < 3; i++) note("square", 880, i * 0.18, 0.12, 0.25);
  },
};

export function play(name) {
  if (muted || !audio || audio.state !== "running") return;
  SOUNDS[name]();
}
