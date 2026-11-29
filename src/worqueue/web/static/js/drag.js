// Keeps a drag of a row or a card from starting on one of its controls, so that a control only clicks.

// The controls inside a draggable row or card: its label chips and its ⋯ menu.
const CONTROLS = ".label, .task-menu";

// Keeps a drag of `element` (a draggable row or card) from starting on one of its controls. Call it before adding
// the element's own dragstart listener.
export function keepDragsOffControls(element) {
  let onControl = false;
  element.addEventListener("pointerdown", (event) => {
    onControl = event.target instanceof Element && event.target.closest(CONTROLS) !== null;
  });
  element.addEventListener("dragstart", (event) => {
    if (!onControl) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  });
}
