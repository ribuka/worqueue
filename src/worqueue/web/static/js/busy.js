// Shows a write of a detail panel in progress on the button that started it (a spinner, aria-busy, its other writing
// buttons disabled, and the button's form inert), and tells in the toast when it succeeded.

import { showToast } from "./toast.js";

// Returns the spinner put before the text of a busy button.
function spinner() {
  const mark = document.createElement("span");
  mark.className = "spinner";
  mark.setAttribute("aria-hidden", "true");
  return mark;
}

// Returns the busy display of a panel whose buttons `buttons` are disabled while a write of one of them runs:
// {running(), run(work, shown), release()}. `redraw()` draws the panel's buttons again by its own rules once the
// display ends.
export function createBusy(buttons, redraw) {
  // Puts the panel back as before the write shown in progress; null when none is.
  let restoreShown = null;

  // Runs `work` (a Promise of whether the write succeeded) shown in progress from the button `shown.button`, which
  // reads `shown.text` (by default its own text) after the spinner; the button's form, if any, takes nothing typed
  // meanwhile (the reading after the write would lose it). Once it ends, puts the buttons back and redraws them
  // (unless released before), and shows `shown.done` in the toast when the write succeeded.
  async function run(work, { button, text = button.textContent, done }) {
    const label = button.textContent;
    const disabled = buttons.map((other) => other.disabled);
    button.setAttribute("aria-busy", "true");
    button.replaceChildren(spinner(), text);
    for (const other of buttons) other.disabled = true;
    if (button.form !== null) button.form.inert = true;
    const restore = () => {
      button.removeAttribute("aria-busy");
      button.textContent = label;
      buttons.forEach((other, index) => {
        other.disabled = disabled[index];
      });
      if (button.form !== null) button.form.inert = false;
    };
    restoreShown = restore;
    let succeeded = false;
    try {
      succeeded = await work();
    } finally {
      if (restoreShown === restore) release();
    }
    if (succeeded) showToast(done);
  }

  // Ends the display of the write in progress, if any, while the write goes on (its toast still told): when the panel
  // shows something else (another task, a draft, or nothing), which takes what is typed and its own writes at once.
  function release() {
    if (restoreShown === null) return;
    restoreShown();
    restoreShown = null;
    redraw();
  }

  // Returns whether a write is shown in progress: the panel leaves its buttons as they are meanwhile.
  return { running: () => restoreShown !== null, run, release };
}
