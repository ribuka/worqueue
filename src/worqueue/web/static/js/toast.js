// Tells that a write succeeded (e.g. 保存しました) in the toast at the bottom of the screen (#toast), for a moment.

import { lineIcon } from "./svg.js";

// How long the toast is shown, in ms, and how long it takes to fade in or out (that of `.toast` in app.css).
const SHOWN_MS = 2000;
const FADE_MS = 150;
// The check mark before the text.
const CHECK = ["M3 8.5l3 3 7-7"];

const toast = document.getElementById("toast");
let hideTimer = null;
let fadeTimer = null;

// Shows `text` in the toast for SHOWN_MS; while it is shown, replaces its text and counts the time again.
export function showToast(text) {
  clearTimeout(hideTimer);
  clearTimeout(fadeTimer);
  const words = document.createElement("span");
  words.textContent = text;
  toast.hidden = false;
  toast.replaceChildren(lineIcon(CHECK), words);
  // Read the layout once shown, so that the fading in starts from the hidden toast's opacity.
  toast.getBoundingClientRect();
  toast.classList.add("shown");
  hideTimer = setTimeout(hide, SHOWN_MS);
}

// Fades the toast out, then hides it.
function hide() {
  toast.classList.remove("shown");
  fadeTimer = setTimeout(() => {
    toast.hidden = true;
  }, FADE_MS);
}
