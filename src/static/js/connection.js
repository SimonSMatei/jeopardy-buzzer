// The live connection to the server, shared by every page.
//
// Usage:
//   const conn = new Connection(() => ({ type: "hello", role: "board" }), {
//     onState(state) { ... },        // the game changed: redraw
//     onWelcome(msg) { ... },        // connected (again); msg.theme etc.
//     onMessage(msg) { ... },        // anything else (errors, buzz results, connections)
//     onStatus(connected) { ... },   // connected / disconnected
//     onWrongPin() { ... },          // host pages: ask for the PIN again
//     onReplaced() { ... },          // team phones: another device took over this team
//   });
//   conn.send({ type: "buzz" });
//
// Keeping it honest:
//   - If the connection drops (Wi-Fi blip, server restart), it reconnects by itself and
//     the server sends the current state again, so pages never need a refresh.
//   - The server pings every 2 s. If nothing arrives for 7 s, the connection is treated
//     as dead even if the browser hasn't noticed (common after a phone sleeps).
//   - When the page comes back on screen (phone unlocked, tab switched back), a
//     connection that's been quiet is replaced straight away.

const QUIET_LIMIT = 7000;   // ms without any message = dead connection
const WAKE_CHECK = 3000;    // ms of quiet that's suspicious when the page wakes up

export class Connection {
  constructor(makeHello, handlers = {}) {
    this.makeHello = makeHello; // a function, so e.g. a newly typed PIN is used on retry
    this.handlers = handlers;
    this.retryDelay = 500;
    this.connected = false;
    this.stopped = false;     // true after a wrong PIN or a takeover: no auto-reconnect
    this.lastHeard = performance.now();
    this.retryTimer = null;
    this.open();

    setInterval(() => {
      if (this.connected && performance.now() - this.lastHeard > QUIET_LIMIT) this.restart();
    }, 1000);

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible" || this.stopped) return;
      const quiet = performance.now() - this.lastHeard > WAKE_CHECK;
      if (!this.connected || quiet) this.restart();
    });
  }

  open() {
    this.stopped = false;
    clearTimeout(this.retryTimer);
    this.lastHeard = performance.now();
    // ws:// is the WebSocket version of http://; location.host = this server's address.
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${location.host}/ws`);
    this.ws = ws;

    ws.onopen = () => {
      this.retryDelay = 500;
      ws.send(JSON.stringify(this.makeHello()));
    };

    ws.onmessage = (event) => {
      this.lastHeard = performance.now();
      const msg = JSON.parse(event.data);
      if (msg.type === "ping") {
        ws.send(JSON.stringify({ type: "pong", t: msg.t })); // lets the server time us
      } else if (msg.type === "welcome") {
        this.setConnected(true);
        this.handlers.onWelcome?.(msg);
      } else if (msg.type === "state") {
        this.handlers.onState?.(msg.state);
      } else if (msg.type !== "replaced") {
        this.handlers.onMessage?.(msg);
      }
    };

    ws.onclose = (event) => {
      if (ws !== this.ws) return; // an old connection we already replaced
      this.setConnected(false);
      if (event.code === 4003) {  // wrong PIN: don't keep retrying with the same one
        this.stopped = true;
        this.handlers.onWrongPin?.();
        return;
      }
      if (event.code === 4001) {  // another device took over this team
        this.stopped = true;
        this.handlers.onReplaced?.();
        return;
      }
      // Try again soon, waiting a little longer each time (up to 5 s).
      this.retryTimer = setTimeout(() => this.open(), this.retryDelay);
      this.retryDelay = Math.min(this.retryDelay * 2, 5000);
    };
  }

  // Give up on the current connection (it may be dead without knowing it) and start a
  // fresh one right away.
  restart() {
    const old = this.ws;
    this.ws = null;
    old.onclose = old.onmessage = null;
    old.close();
    this.setConnected(false);
    this.retryDelay = 500;
    this.open();
  }

  send(msg) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(msg));
    return true;
  }

  setConnected(connected) {
    this.connected = connected;
    document.body.classList.toggle("offline", !connected);
    this.handlers.onStatus?.(connected);
  }
}
