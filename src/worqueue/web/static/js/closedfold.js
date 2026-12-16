// Folds the closed column of the status board (with or without lanes) into a narrow strip: the button on its heading
// that folds and opens it, and whether it is folded, kept in localStorage.

import { keepKind, storedKind } from "./boardchoice.js";
import { showsStatus } from "./filter.js";
import { OPEN_STATUSES } from "./status.js";
import { CLOSED } from "./statusdrop.js";
import { lineIcon } from "./svg.js";

// Where localStorage keeps whether the closed column is folded: "open" (the default) or "folded".
const KEY = "worqueue.board.closed";
const OPEN = "open";
const FOLDED = "folded";
// The icons of the button, as those of the detail panel's: » folds the column to the right, « opens it.
const FOLD_ICON = ["M4 4l4 4-4 4M8.5 4l4 4-4 4"];
const OPEN_ICON = ["M12 4 8 8l4 4M7.5 4l-4 4 4 4"];

// Returns whether the closed column can be folded under the filter's status `filterStatus`: only when the four status
// columns are shown (the default, open). Folded under a filter that shows the closed column alone, nothing would show.
export function canFold(filterStatus) {
  return [...OPEN_STATUSES, CLOSED].every((status) => showsStatus(filterStatus, status));
}

// Returns {render(target, heading, foldable)}, which draws the closed column of `target` (the element whose grid holds
// the columns: `.board-columns`, or `.lanes` for the lanes) folded or open, as kept in localStorage when the page
// opened or as chosen on the page since. `heading` is the closed column's heading, which holds the button
// (`.column-fold`) at its end. When `foldable` is false (see canFold) or the columns are hidden, the
// column is drawn open and the heading holds no button; what is kept does not change. A press of the button folds or
// opens the column at once (nothing is read again) and keeps it (in localStorage when it can be written).
export function createClosedFold() {
  let state = storedKind(KEY, [OPEN, FOLDED]);

  function draw(target, button) {
    const folded = state === FOLDED;
    target.toggleAttribute("data-closed-folded", folded);
    const text = folded ? "closed の列を開く" : "closed の列を畳む";
    button.setAttribute("aria-label", text);
    button.title = text;
    button.setAttribute("aria-expanded", String(!folded));
    button.replaceChildren(lineIcon(folded ? OPEN_ICON : FOLD_ICON));
  }

  function render(target, heading, foldable) {
    let button = heading.querySelector(":scope > .column-fold");
    if (!foldable) {
      button?.remove();
      target.removeAttribute("data-closed-folded");
      return;
    }
    if (button === null) {
      button = document.createElement("button");
      button.type = "button";
      button.className = "icon-button column-fold";
      button.addEventListener("click", () => {
        state = state === FOLDED ? OPEN : FOLDED;
        keepKind(KEY, state);
        draw(target, button);
      });
      heading.append(button);
    }
    draw(target, button);
  }

  return { render };
}
