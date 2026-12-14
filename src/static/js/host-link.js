// The host's connection, shared by /host (laptop) and /remote (phone): the PIN is
// remembered by the browser, and a wrong PIN asks again instead of retrying forever.
//
// Usage:
//   const link = new HostLink({
//     onState(state) { ... }, onError(message) { ... },
//     onWelcome(msg) { ... }, onNeedPin(problem) { ... }, onStatus(connected) { ... },
//   });
//   link.start();             // connects if a PIN is saved, otherwise calls onNeedPin
//   link.login("1234");       // from the page's PIN form
//   link.send({ type: "correct" });

import { Connection } from "./connection.js";

const PIN_KEY = "jeopardyHostPin";

export class HostLink {
  constructor(handlers) {
    this.handlers = handlers;
    this.conn = null;
  }

  start() {
    // ?pin=1234 in the address logs straight in (e.g. from a QR code). The PIN is then
    // removed from the address bar so it doesn't sit in the browser history.
    const params = new URLSearchParams(location.search);
    if (params.has("pin")) {
      localStorage.setItem(PIN_KEY, params.get("pin"));
      params.delete("pin");
      const rest = params.toString();
      history.replaceState(null, "", location.pathname + (rest ? `?${rest}` : ""));
    }
    if (localStorage.getItem(PIN_KEY)) {
      this.connect();
    } else {
      this.handlers.onNeedPin?.("");
    }
  }

  login(pin) {
    localStorage.setItem(PIN_KEY, pin.trim());
    this.connect();
  }

  connect() {
    if (this.conn) {
      this.conn.open(); // try again with the new PIN
      return;
    }
    this.conn = new Connection(
      () => ({ type: "hello", role: "host", pin: localStorage.getItem(PIN_KEY) }),
      {
        onWelcome: (msg) => this.handlers.onWelcome?.(msg),
        onState: (state) => this.handlers.onState?.(state),
        onStatus: (connected) => this.handlers.onStatus?.(connected),
        onMessage: (msg) => {
          if (msg.type === "error") this.handlers.onError?.(msg.message);
          if (msg.type === "connections") this.handlers.onConnections?.(msg);
        },
        onWrongPin: () => {
          localStorage.removeItem(PIN_KEY);
          this.handlers.onNeedPin?.("That PIN isn't right. Check the server window.");
        },
      },
    );
  }

  send(msg) {
    if (this.conn && this.conn.send(msg)) return true;
    this.handlers.onError?.("Not connected to the server.");
    return false;
  }
}
