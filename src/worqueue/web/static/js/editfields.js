// The fields of the detail panels' edit forms (the task's and the note's) that pick from what the server has: the
// buckets offered to the bucket field, the labels picked in a popup, and the tasks picked in a popup.

import { getBuckets, getLabels, getQueue } from "./api.js";
import { createDependencyPicker, dependencyChips } from "./dependencies.js";
import { createLabelPicker, labelChips, withLabelColors } from "./labels.js";

// Wires the buckets offered to the bucket field (`datalist`) and returns {load()}, which reads GET /api/buckets and
// lists their names in their order. Only the latest read is drawn; one that fails shows its error and offers none
// (the field still takes any name).
export function createBucketOptions(datalist, showError) {
  let reads = 0;

  function draw(names) {
    datalist.replaceChildren(
      ...names.map((name) => {
        const option = document.createElement("option");
        option.value = name;
        return option;
      }),
    );
  }

  return {
    load() {
      const mine = ++reads;
      getBuckets().then(
        (answer) => {
          if (mine === reads) draw(answer.buckets.map((bucket) => bucket.name));
        },
        (error) => {
          if (mine !== reads) return;
          draw([]);
          showError(error.message);
        },
      );
    },
  };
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
