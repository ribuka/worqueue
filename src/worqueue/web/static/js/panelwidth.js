// Changes the width of the detail panels (--detail-width, which the task's and the note's share) by the handle at the
// left edge of the panel shown (either, as they never show together): dragged, or moved by the arrow keys, and back to
// the default on a double click. The width chosen is kept in localStorage and kept within the window.

// The key of localStorage that keeps the width chosen, in CSS pixels.
const STORAGE_KEY = "worqueue.detailWidth";
// The narrowest width; the widest is this share of the window's width (never narrower than the narrowest).
const MIN_WIDTH = 360;
const MAX_SHARE = 0.6;
// How far an arrow key moves the edge.
const KEY_STEP = 16;

// Returns the width chosen and kept in localStorage, or null when none is (or it cannot be read).
function keptWidth() {
  try {
    const kept = Number.parseInt(localStorage.getItem(STORAGE_KEY) ?? "", 10);
    return Number.isFinite(kept) ? kept : null;
  } catch {
    return null;
  }
}

// Keeps the width chosen in localStorage (null forgets it), when it can be written.
function keepWidth(width) {
  try {
    if (width === null) localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, String(width));
  } catch {
    // Storage may be blocked; the width still changes, only not across loads.
  }
}

// Returns the widest width for the window now.
const maxWidth = () => Math.max(MIN_WIDTH, Math.round(window.innerWidth * MAX_SHARE));

// Returns `width` kept between the narrowest and the widest.
const clamped = (width) => Math.min(Math.max(width, MIN_WIDTH), maxWidth());

// Wires `handle` (a `role="separator"` element at the panel's left edge) and applies the width kept, if any.
export function createPanelWidth(handle) {
  const root = document.documentElement;
  // Returns the width the panels have now.
  const current = () => Number.parseFloat(getComputedStyle(root).getPropertyValue("--detail-width"));
  // The default width, of the CSS (read before any width is applied).
  const byDefault = current();
  // The width chosen (null: the default), applied within the window as it is now.
  let chosen = keptWidth();

  // Applies the width chosen (or the default) within the window; the default within it is left to the CSS.
  function apply() {
    const width = clamped(chosen ?? byDefault);
    if (chosen === null && width === byDefault) root.style.removeProperty("--detail-width");
    else root.style.setProperty("--detail-width", `${width}px`);
    handle.setAttribute("aria-valuemin", String(MIN_WIDTH));
    handle.setAttribute("aria-valuemax", String(maxWidth()));
    handle.setAttribute("aria-valuenow", String(Math.round(current())));
  }

  function choose(width) {
    chosen = clamped(Math.round(width));
    apply();
  }

  handle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    // No text is selected while dragging, and the moves still come here outside the handle.
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    handle.toggleAttribute("data-dragging", true);
    const start = { x: event.clientX, width: current() };
    const move = (moved) => choose(start.width + start.x - moved.clientX);
    const end = () => {
      handle.removeEventListener("pointermove", move);
      handle.toggleAttribute("data-dragging", false);
      keepWidth(chosen);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("lostpointercapture", end, { once: true });
  });
  handle.addEventListener("dblclick", () => {
    chosen = null;
    apply();
    keepWidth(null);
  });
  // The panel is at the right: ← moves its left edge left (wider), → right (narrower).
  handle.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: KEY_STEP, ArrowRight: -KEY_STEP }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    choose(current() + step);
    keepWidth(chosen);
  });
  window.addEventListener("resize", apply);
  apply();
}
