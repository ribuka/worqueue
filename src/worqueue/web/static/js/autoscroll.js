// Scrolls the page while something is dragged near the top of what shows below the top bar, or near the bottom of
// the screen, so that a row or a card can be taken past what is on the screen.
//
// The browser's own scrolling in a drag starts only within a few pixels of the screen's edge, which is under the
// sticky top bar: without this, the pointer has to cross the bar to scroll up.

// How far from the edge (below the top bar, above the screen's bottom) the scrolling starts, in CSS pixels.
const ZONE = 48;
// The scroll per frame at the edge (and over the top bar), in CSS pixels. It grows from 0 at the zone's inner end.
const MAX_STEP = 20;

// Returns the scroll per frame for a pointer at `y` (in the viewport): negative up, positive down, 0 for none.
// `top` is the bottom of the top bar and `bottom` the bottom of the screen.
export function scrollStep(y, top, bottom) {
  const ramp = (depth) => Math.round((MAX_STEP * Math.min(depth, ZONE)) / ZONE);
  if (y < top + ZONE) return -ramp(top + ZONE - y);
  if (y > bottom - ZONE) return ramp(y - (bottom - ZONE));
  return 0;
}

// Wires the scrolling once for the whole page. It runs from a drag's dragover until the drag ends, drops, or leaves
// the window, every frame, so that it goes on while the pointer stays still.
export function scrollWhileDragging() {
  const bar = document.querySelector("header.bar");
  let pointerY = null;
  let frame = null;

  function step() {
    const top = Math.max(bar.getBoundingClientRect().bottom, 0);
    const delta = scrollStep(pointerY, top, window.innerHeight);
    if (delta !== 0) window.scrollBy(0, delta);
    frame = requestAnimationFrame(step);
  }

  function stop() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
  }

  document.addEventListener("dragover", (event) => {
    pointerY = event.clientY;
    if (frame === null) frame = requestAnimationFrame(step);
  });
  document.addEventListener("dragend", stop);
  document.addEventListener("drop", stop);
  // Leaving the window: the next dragover (back in the window) starts it again.
  document.addEventListener("dragleave", (event) => {
    if (event.relatedTarget === null) stop();
  });
}
