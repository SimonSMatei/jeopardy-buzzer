// Ask the browser to keep the screen on while this page is showing.
//
// Browsers only allow this on secure pages: https://, or http://localhost. So it works
// for the TV board on the laptop itself, but usually NOT on phones (they load the page
// over plain http from the laptop's address). For phones and tablets, set the screen
// timeout to the longest option during setup (see the venue checklist in SPEC.md).

export function keepScreenAwake() {
  if (!("wakeLock" in navigator)) return; // not allowed here: nothing to do

  const request = () => navigator.wakeLock.request("screen").catch(() => {});
  request();
  // The browser lets go of the lock whenever the page is hidden; ask again on return.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") request();
  });
}
