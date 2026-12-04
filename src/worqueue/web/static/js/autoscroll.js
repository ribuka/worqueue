// Scrolls the page while something is dragged near the top of what shows below the top bar, or near the bottom of
// the screen, and the board's columns that scroll sideways while it is dragged near their left or right end, so that
// a row or a card can be taken past what is on the screen.
//
// The browser's own scrolling in a drag starts only within a few pixels of the screen's edge, which is under the
// sticky top bar: without this, the pointer has to cross the bar to scroll up.

// How far from the edge (below the top bar, above the screen's bottom; inside the columns' left and right ends) the
// scrolling starts, in CSS pixels.
const ZONE = 48;
// The scroll per frame at the edge (and over the top bar), in CSS pixels. It grows from 0 at the zone's inner end.
const MAX_STEP = 20;

// Returns the scroll per frame for a pointer at `at` (in the viewport) between `start` and `end` on one axis:
// negative back (up, left), positive forward (down, right), 0 for none. Vertically `start` is the bottom of the top
// bar and `end` the bottom of the screen; sideways they are the left and right ends of the board's columns.
export function scrollStep(at, start, end) {
  const ramp = (depth) => Math.round((MAX_STEP * Math.min(depth, ZONE)) / ZONE);
  if (at < start + ZONE) return -ramp(start + ZONE - at);
  if (at > end - ZONE) return ramp(at - (end - ZONE));
  return 0;
}

// Returns the board's columns (`.board-columns`) under the pointer of a drag event when they scroll sideways, or null.
function sidewaysOf(event) {
  const columns = event.target instanceof Element ? event.target.closest(".board-columns") : null;
  return columns !== null && columns.scrollWidth > columns.clientWidth ? columns : null;
}

// Wires the scrolling once for the whole page. It runs from a drag's dragover until the drag ends, drops, or leaves
// the window, every frame, so that it goes on while the pointer stays still.
export function scrollWhileDragging() {
  const bar = document.querySelector("header.bar");
  let pointerX = null;
  let pointerY = null;
  // The columns that scroll sideways under the pointer at the last dragover, or null.
  let sideways = null;
  let frame = null;

  function step() {
    const top = Math.max(bar.getBoundingClientRect().bottom, 0);
    const delta = scrollStep(pointerY, top, window.innerHeight);
    if (delta !== 0) window.scrollBy(0, delta);
    if (sideways !== null) {
      const rect = sideways.getBoundingClientRect();
      const across = scrollStep(pointerX, rect.left, rect.right);
      if (across !== 0) sideways.scrollLeft += across;
    }
    frame = requestAnimationFrame(step);
  }

  function stop() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
  }

  document.addEventListener("dragover", (event) => {
    pointerX = event.clientX;
    pointerY = event.clientY;
    sideways = sidewaysOf(event);
    if (frame === null) frame = requestAnimationFrame(step);
  });
  document.addEventListener("dragend", stop);
  document.addEventListener("drop", stop);
  // Leaving the window: the next dragover (back in the window) starts it again.
  document.addEventListener("dragleave", (event) => {
    if (event.relatedTarget === null) stop();
  });
}
