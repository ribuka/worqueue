// Keeps which columns the board shows (by status, by bucket, or by assignee), in localStorage, and wires the buttons
// that choose it.

// The key of localStorage that keeps the kind of the columns.
const STORAGE_KEY = "worqueue.board.columns";
// The kinds of the columns: the first is the one when localStorage keeps none, or one it does not know.
const KINDS = ["status", "bucket", "assignee"];

// Returns the kind of the columns localStorage keeps, or "status" when it keeps none, one it does not know, or cannot
// be read.
function storedKind() {
  let kept = null;
  try {
    kept = localStorage.getItem(STORAGE_KEY);
  } catch {
    // Storage may be blocked; the board then starts by status.
  }
  return KINDS.includes(kept) ? kept : KINDS[0];
}

// Wires the buttons of `group` (each with `data-columns` of a kind) once and returns {kind()}: the kind chosen, as
// localStorage keeps it when the page opens. A press of another kind's button keeps it (in localStorage when it can be
// written; on the page in any case) and runs `onChange()`; a press of the kind chosen does nothing.
export function createColumnsChoice(group, onChange) {
  let kind = storedKind();
  const buttons = [...group.querySelectorAll("button[data-columns]")];

  function draw() {
    for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.columns === kind));
  }

  for (const button of buttons) {
    button.addEventListener("click", () => {
      if (button.dataset.columns === kind) return;
      kind = button.dataset.columns;
      try {
        localStorage.setItem(STORAGE_KEY, kind);
      } catch {
        // Storage may be blocked; the kind is kept until the page is read again.
      }
      draw();
      onChange();
    });
  }
  draw();

  return { kind: () => kind };
}
