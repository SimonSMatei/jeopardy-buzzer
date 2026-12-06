// The live connection to the server, shared by every page.
//
// Usage:
//   const conn = new Connection(() => ({ type: "hello", role: "board" }), {
//     onState(state) { ... },        // the game changed: redraw
//     onWelcome(msg) { ... },        // connected (again); msg.theme etc.
//     onMessage(msg) { ... },        // anything else (errors, buzz results)
//     onWrongPin() { ... },          // host pages: ask for the PIN again
//   });
//   conn.send({ type: "buzz" });
//
// If the connection drops (Wi-Fi blip, server restart), it reconnects by itself and
// the server sends the current state again, so pages never need a refresh.

export class Connection {
  constructor(makeHello, handlers = {}) {
    this.makeHello = makeHello; // a function, so e.g. a newly typed PIN is used on retry
    this.handlers = handlers;
    this.retryDelay = 500;
    this.connected = false;
    this.open();
  }

  open() {
    // ws:// is the WebSocket version of http://; location.host = this server's address.
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${location.host}/ws`);
    this.ws = ws;

    ws.onopen = () => {
      this.retryDelay = 500;
      ws.send(JSON.stringify(this.makeHello()));
    };

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "welcome") {
        this.setConnected(true);
        this.handlers.onWelcome?.(msg);
      } else if (msg.type === "state") {
        this.handlers.onState?.(msg.state);
      } else {
        this.handlers.onMessage?.(msg);
      }
    };

    ws.onclose = (event) => {
      this.setConnected(false);
      if (event.code === 4003) {  // wrong PIN: don't keep retrying with the same one
        this.handlers.onWrongPin?.();
        return;
      }
      // Try again soon, waiting a little longer each time (up to 5 s).
      setTimeout(() => this.open(), this.retryDelay);
      this.retryDelay = Math.min(this.retryDelay * 2, 5000);
    };
  }

  send(msg) {
    if (this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(msg));
    return true;
  }

  setConnected(connected) {
    this.connected = connected;
    document.body.classList.toggle("offline", !connected);
    this.handlers.onStatus?.(connected);
  }
}
