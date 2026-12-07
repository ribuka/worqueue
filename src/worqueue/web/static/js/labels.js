// Draws label chips, colored as labels.yml says or else from their names, and the checklist that picks labels (the
// filter bars' and the detail panels'; the notes' filter bar picks people by it too).

const COLORS = 8;
// The color of each label that has one in labels.yml (#rrggbb), from the latest GET /api/labels read.
let colors = new Map();

// Returns the index (0 to 7) of a label's color: the 32-bit FNV-1a of the name over its UTF-16 code units, modulo 8.
export function labelColor(name) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < name.length; i++) {
    hash = Math.imul(hash ^ name.charCodeAt(i), 0x01000193) >>> 0;
  }
  return hash % COLORS;
}

// The lightness under which a chip's text is white, as GitHub's labels have it.
const WHITE_TEXT_BELOW = 0.453;

// Returns the text color of a chip on the background `color` (#rrggbb), as GitHub's labels pick it: white when the
// lightness (0.2126 R + 0.7152 G + 0.0722 B, of the sRGB values as they are, over 255) is under 0.453, else black.
export function chipTextColor(color) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  const lightness = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return lightness < WHITE_TEXT_BELOW ? "#ffffff" : "#000000";
}

// Counts the reads of GET /api/labels passed to withLabelColors, and the latest one whose colors are kept.
let readsStarted = 0;
let readKept = 0;

// Waits for `read` (a Promise of GET /api/labels, just started) and returns its answer. Its colors are kept for the
// chips drawn from now on, and the chips already on the page (drawn before the labels were read) are painted again;
// unless a read started later, by any caller, has already been kept: an older answer that arrives late never puts
// back the colors from before a change.
export async function withLabelColors(read) {
  const mine = ++readsStarted;
  const answer = await read;
  if (mine > readKept) {
    readKept = mine;
    colors = new Map(answer.labels.filter((l) => l.color !== null).map((l) => [l.name, l.color]));
    for (const chip of document.querySelectorAll("[data-chip]")) paintChip(chip, chip.dataset.chip);
  }
  return answer;
}

// Makes `element` the chip of the label `name`: with the label's color of labels.yml as its background and the text
// color that reads on it, or else the class label-<n> of the color from its name.
export function paintChip(element, name) {
  const color = colors.get(name);
  element.dataset.chip = name;
  element.classList.add("label");
  for (let i = 0; i < COLORS; i++) element.classList.toggle(`label-${i}`, color === undefined && i === labelColor(name));
  element.style.backgroundColor = color ?? "";
  element.style.color = color === undefined ? "" : chipTextColor(color);
}

// Returns one chip. With `onClick`, it is a button that runs `onClick(name)` and keeps the click from reaching
// the row or card around it.
export function labelChip(name, onClick = null) {
  const chip = document.createElement(onClick === null ? "span" : "button");
  paintChip(chip, name);
  chip.textContent = name;
  if (onClick !== null) {
    chip.type = "button";
    chip.addEventListener("click", (event) => {
      event.stopPropagation();
      onClick(name);
    });
  }
  return chip;
}

// Returns the chips of `names` in their order, in one container.
export function labelChips(names, onClick = null) {
  const span = document.createElement("span");
  span.className = "labels";
  span.append(...names.map((name) => labelChip(name, onClick)));
  return span;
}

// Returns whether `typed` (already trimmed) can be made a new label: not empty, without "," or a line break,
// not exactly "." or ".." (the server refuses them: a URL would collapse them as dot segments), and not one of
// `names`.
export function canCreate(typed, names) {
  return typed !== "" && !/[,\r\n]/.test(typed) && typed !== "." && typed !== ".." && !names.includes(typed);
}

// Wires a checklist of labels inside `root` (an input that narrows it, a `.picker-list`, and for creating, a
// `.picker-message`) and returns {render(labels, selected)}. `labels` is [{name, count}] from GET /api/labels;
// the names in `selected` are checked, and listed even when not in `labels`. `onToggle(name, checked)` runs when
// a box changes; `onCreate(name)`, if given, runs for a new name typed (its row or Enter). `show(name)` returns what a
// row shows of its name: by default its chip (the notes' filter bar picks people by the same list, shown as text).
export function createLabelPicker(root, { onToggle, onCreate = null, show = labelChip }) {
  const input = root.querySelector("input");
  const list = root.querySelector(".picker-list");
  const message = root.querySelector(".picker-message");
  let labels = [];
  let selected = [];

  const names = () => [...new Set([...labels.map((l) => l.name), ...selected])].sort();

  function create() {
    const typed = input.value.trim();
    if (!canCreate(typed, names())) return;
    input.value = "";
    onCreate(typed);
  }

  function draw() {
    const typed = input.value.trim();
    const counts = new Map(labels.map((l) => [l.name, l.count]));
    const all = names();
    const lower = typed.toLowerCase();
    const items = all
      .filter((name) => name.toLowerCase().includes(lower))
      .map((name) => checkItem(name, show(name), counts.get(name), selected.includes(name), onToggle));
    if (onCreate !== null && canCreate(typed, all)) items.unshift(createItem(typed, create));
    list.replaceChildren(...items);
    if (message !== null) message.hidden = !typed.includes(",");
  }

  input.addEventListener("input", draw);
  // Enter in the picker never submits a form around it; in the input it creates the name typed.
  root.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || !(event.target instanceof HTMLInputElement)) return;
    event.preventDefault();
    if (event.target === input && onCreate !== null) create();
  });

  return {
    render(nextLabels, nextSelected) {
      labels = nextLabels;
      selected = nextSelected;
      draw();
    },
    // Empties the input.
    clear() {
      input.value = "";
      draw();
    },
  };
}

// Returns the row of one label: its box, `shown` (its chip), and how many tasks have it (if known).
function checkItem(name, shown, count, checked, onToggle) {
  const label = document.createElement("label");
  label.className = "picker-item";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = checked;
  box.addEventListener("change", () => onToggle(name, box.checked));
  label.append(box, shown);
  if (count !== undefined) {
    const number = document.createElement("span");
    number.className = "picker-count muted";
    number.textContent = String(count);
    label.append(number);
  }
  const li = document.createElement("li");
  li.append(label);
  return li;
}

// Returns the row of a picker that makes `name` (a label, or the bucket of an edit form) by `create()`.
export function createItem(name, create) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "picker-create";
  button.textContent = `「${name}」を作る`;
  button.addEventListener("click", create);
  const li = document.createElement("li");
  li.append(button);
  return li;
}
