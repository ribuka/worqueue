// The fields of the detail panels' edit forms (the task's and the note's) that pick from what the server has: the
// bucket, the labels, and the tasks, each picked in a popup.

import { getBuckets, getLabels, getQueue } from "./api.js";
import { createDependencyPicker, dependencyChips } from "./dependencies.js";
import { menuItem, NO_BUCKET } from "./filter.js";
import { canCreate, createItem, createLabelPicker, labelChips, withLabelColors } from "./labels.js";

// Returns a function that gives a Promise resolved once the press of the pointer on `element` under way has ended, its
// click included (at once without a press). Rows replaced between the press and the release would lose the click: the
// browser sends no click to the row that took the place of the one pressed.
function createPressWait(element) {
  let ended = Promise.resolve();
  element.addEventListener("pointerdown", () => {
    ended = new Promise((resolve) => {
      const ending = new AbortController();
      const end = () => {
        ending.abort();
        // The browser sends the click right after the release, before a timer runs.
        setTimeout(resolve);
      };
      for (const type of ["pointerup", "pointercancel"]) {
        window.addEventListener(type, end, { capture: true, signal: ending.signal });
      }
    });
  });
  return () => ended;
}

// Wires the bucket field: the chip of the bucket picked (`chip`, none without one) and the popup that picks it (`menu`,
// a `details.menu` holding an input and a `.picker-list`), which reads GET /api/buckets each time it opens (only the
// latest read is drawn, after the press of a row under way; one that fails shows its error). The popup lists the
// buckets' names in their order (with the one picked, even when not among them), narrowed by the input; a name typed
// that is not there (and can be one: see canCreate, and not NO_BUCKET) has a row that makes it, as Enter does. Picking
// a row closes the popup. It has no row for none: the form is sent only with a bucket (see missing).
// Returns {reset(name), selected(), missing()}: what is picked (a name, or null for none) is kept here until the form
// is saved. `onPick()` is called after each change of what is picked.
export function createBucketField(menu, chip, showError, onPick) {
  const input = menu.querySelector("input");
  const list = menu.querySelector(".picker-list");
  let picked = null;
  let known = [];
  // Counts the reads: only the latest one answered is drawn.
  let reads = 0;
  const pressEnded = createPressWait(list);

  const names = () => [...new Set([...known, ...(picked === null ? [] : [picked])])].sort();

  function pick(name) {
    picked = name;
    chip.replaceChildren(...(name === null ? [] : [bucketChip(name)]));
    onPick();
  }

  function choose(name) {
    menu.open = false;
    input.value = "";
    pick(name);
  }

  function creatable() {
    const typed = input.value.trim();
    return canCreate(typed, [...names(), NO_BUCKET]) ? typed : null;
  }

  function draw() {
    const lower = input.value.trim().toLowerCase();
    const items = names()
      .filter((name) => name.toLowerCase().includes(lower))
      .map((name) => menuItem(menu, picked === name, [name], "menu-item", () => choose(name)));
    const typed = creatable();
    if (typed !== null) items.unshift(createItem(typed, () => choose(typed)));
    list.replaceChildren(...items);
  }

  input.addEventListener("input", draw);
  // Enter in the popup never submits the form; in the input it makes the name typed.
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const typed = creatable();
    if (typed !== null) choose(typed);
  });
  menu.addEventListener("toggle", () => {
    if (!menu.open) return;
    draw();
    const mine = ++reads;
    getBuckets()
      .then(async (response) => {
        await pressEnded();
        if (mine !== reads) return;
        known = response.buckets.map((bucket) => bucket.name);
        if (menu.open) draw();
      })
      .catch((error) => {
        if (mine === reads) showError(error.message);
      });
  });

  return {
    reset(name) {
      menu.open = false;
      input.value = "";
      known = [];
      pick(name);
    },
    selected: () => picked,
    // Returns whether no bucket is picked, showing then that one must be (as an error) and focusing the popup's
    // button: a form without a bucket is not sent (the user's choice: a bucket forgotten is caught when saving).
    missing() {
      if (picked !== null) return false;
      showError("バケットを選んでください");
      menu.querySelector("summary").focus();
      return true;
    },
  };
}

// Returns the chip of the bucket `name`.
function bucketChip(name) {
  const span = document.createElement("span");
  span.className = "bucket-chip";
  span.textContent = name;
  return span;
}

// Wires the labels field: the chips of the labels picked (`chips`) and the popup that picks them (`menu`, a
// `details.menu`), which reads GET /api/labels each time it opens. Returns {reset(names), selected()}: what is
// picked is kept here until the form is saved. Labels already on the task keep their order; new ones follow in
// the order picked. `onPick()` is called after each change of what is picked.
export function createLabelField(menu, chips, showError, onPick) {
  let picked = [];
  let known = [];
  const picker = createLabelPicker(menu.querySelector(".picker"), {
    onToggle: (name, checked) => pick(checked ? [...picked, name] : picked.filter((l) => l !== name)),
    onCreate: (name) => pick([...picked, name]),
  });

  function pick(names) {
    picked = names;
    chips.replaceChildren(labelChips(picked));
    picker.render(known, picked);
    onPick();
  }

  menu.addEventListener("toggle", () => {
    if (!menu.open) return;
    withLabelColors(getLabels())
      .then((response) => {
        known = response.labels;
        picker.render(known, picked);
      })
      .catch((error) => showError(error.message));
  });

  return {
    reset(names) {
      menu.open = false;
      picker.clear();
      pick([...names]);
    },
    selected: () => picked,
  };
}

// Wires a field of tasks (a task's dependencies, a note's tasks): the chips of the tasks picked (`chips`) and the popup
// that picks them (`menu`, a `details.menu`; see createDependencyPicker), which reads GET /api/queue each time it
// opens. Returns {reset(tasks, self), selected()}: what is picked ([{id, title, status}]) is kept here until the form
// is saved; `self` is the ID of the task edited, never offered (null for none). Tasks already in the field keep their
// order; new ones follow in the order picked. `onPick()` is called after each change of what is picked.
export function createDependencyField(menu, chips, showError, onPick) {
  let picked = [];
  let queue = [];
  let self = null;
  const picker = createDependencyPicker(menu.querySelector(".picker"), {
    onToggle: (dependency, checked) =>
      pick(checked ? [...picked, dependency] : picked.filter((d) => d.id !== dependency.id)),
    onError: showError,
  });

  function pick(dependencies) {
    picked = dependencies;
    chips.replaceChildren(dependencyChips(picked));
    picker.render(queue, picked, self);
    onPick();
  }

  menu.addEventListener("toggle", () => {
    if (!menu.open) return;
    getQueue()
      .then((response) => {
        queue = response.tasks;
        picker.render(queue, picked, self);
      })
      .catch((error) => showError(error.message));
  });

  return {
    reset(dependencies, id) {
      menu.open = false;
      self = id;
      queue = [];
      picker.clear();
      pick([...dependencies]);
    },
    selected: () => picked,
  };
}
