// Keeps a choice of how the board is drawn (such as the kind of its columns) in localStorage, and wires the buttons
// that choose it.

// Returns the kind localStorage keeps under `key`, or the first of `kinds` when it keeps none, one not in `kinds`, or
// cannot be read.
export function storedKind(key, kinds) {
  let kept = null;
  try {
    kept = localStorage.getItem(key);
  } catch {
    // Storage may be blocked; the board then starts by the first kind.
  }
  return kinds.includes(kept) ? kept : kinds[0];
}

// Keeps `kind` in localStorage under `key` when it can be written; the caller keeps it on the page in any case.
export function keepKind(key, kind) {
  try {
    localStorage.setItem(key, kind);
  } catch {
    // Storage may be blocked; the kind is kept until the page is read again.
  }
}

// Wires the buttons of `group` once and returns {kind(), disable(reason)}: `kind()` is the kind chosen, as localStorage
// keeps it under `key` when the page opens; `disable(reason)` makes the buttons unpressable with `reason` as the title
// of `group`, or pressable again for null (the kind chosen stays). Each button names its kind by its `data-<attribute>`; `kinds` are the kinds, the first being the one
// when localStorage keeps none or one it does not know. A press of another kind's button keeps it (in localStorage
// when it can be written; on the page in any case) and runs `onChange()`; a press of the kind chosen does nothing.
export function createChoice(group, { key, attribute, kinds }, onChange) {
  let kind = storedKind(key, kinds);
  const buttons = [...group.querySelectorAll(`button[data-${attribute}]`)];

  function draw() {
    for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset[attribute] === kind));
  }

  for (const button of buttons) {
    button.addEventListener("click", () => {
      if (button.dataset[attribute] === kind) return;
      kind = button.dataset[attribute];
      keepKind(key, kind);
      draw();
      onChange();
    });
  }
  draw();

  function disable(reason) {
    for (const button of buttons) button.disabled = reason !== null;
    if (reason === null) group.removeAttribute("title");
    else group.title = reason;
  }

  return { kind: () => kind, disable };
}
