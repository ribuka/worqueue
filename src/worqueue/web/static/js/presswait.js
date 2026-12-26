// Waits for the press of the pointer on a list to end, so that an answer that redraws the list does not lose the click.

// Returns a function that gives a Promise resolved once the press of the pointer on `element` under way has ended, its
// click included (at once without a press). Rows replaced between the press and the release would lose the click: the
// browser sends no click to the row that took the place of the one pressed.
export function createPressWait(element) {
  let ended = Promise.resolve();
  element.addEventListener("pointerdown", () => {
    ended = new Promise((resolve) => {
      const ending = new AbortController();
      const end = () => {
        ending.abort();
        // The browser sends the click right after the release, before a timer runs.
        setTimeout(resolve);
      };
      for (const type of ["pointerup", "pointercancel"]) {
        window.addEventListener(type, end, { capture: true, signal: ending.signal });
      }
    });
  });
  return () => ended;
}
