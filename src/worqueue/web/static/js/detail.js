// Shows one task in the side panel, first to read (its fields, and its body and history as HTML) and on 編集 as
// a form; sends its edits (its labels picked in a popup), history entries, and completion.

import { closeTask, editTask, getLabels, getTask, logTask } from "./api.js";
import { createLabelPicker, labelChips } from "./labels.js";
import { kindLabel } from "./queue.js";

// The panel does not open a closed task: it is out of the queue.
const CLOSED_STATUSES = ["done", "canceled"];

// Returns the IDs written in the dependencies field ("3, 5"), or null if a part is not an ID.
export function parseDependencies(text) {
  const parts = text.split(",").map((part) => part.trim()).filter((part) => part !== "");
  if (!parts.every((part) => /^\d+$/.test(part))) return null;
  return parts.map(Number);
}

// Returns the fields of `values` that differ from `initial`, comparing lists by their items.
export function changedFields(initial, values) {
  const changed = {};
  for (const [name, value] of Object.entries(values)) {
    if (JSON.stringify(value) !== JSON.stringify(initial[name])) changed[name] = value;
  }
  return changed;
}

// Returns the panel's controller: open(id), reload(), close(), and the forms' handlers.
// `run(action)` runs a write and refreshes the page, `showError(message)` shows an error; app.js gives them.
export function createDetail(run, showError) {
  const panel = document.getElementById("detail");
  const field = (id) => document.getElementById(id);
  let current = null; // {id, version, initial}
  // Counts opens and closes: a response read for an earlier one is dropped.
  let generation = 0;
  const labels = createLabelField(field("edit-labels-menu"), field("edit-labels-chips"), showError);

  // Shows the task in the panel to read, keeping nothing typed before; does nothing if another task was opened,
  // or the panel closed, while it was being read.
  async function open(id) {
    const mine = ++generation;
    const { task, body, version, body_html: bodyHtml, history_html: historyHtml } = await getTask(id);
    if (mine !== generation) return;
    if (CLOSED_STATUSES.includes(task.status)) {
      close();
      return;
    }
    const initial = {
      title: task.title,
      status: task.status,
      kind: task.kind,
      assignee: task.assignee,
      due: task.due,
      depends_on: task.depends_on,
      labels: task.labels,
      body,
    };
    current = { id, version, initial };
    field("detail-title").textContent = `${task.id} ${task.title}`;
    showFields(initial);
    if (body === "") {
      const none = document.createElement("p");
      none.className = "muted";
      none.textContent = "本文はありません";
      field("detail-body").replaceChildren(none);
    } else {
      field("detail-body").innerHTML = bodyHtml;
    }
    field("history").innerHTML = historyHtml;
    fillForm(initial);
    field("log-content").value = "";
    field("done-reason").value = "";
    setEditing(false);
    panel.hidden = false;
  }

  // Shows the fields of the task in the reading mode.
  function showFields(values) {
    const status = field("detail-status");
    status.className = `status-${values.status}`;
    status.textContent = values.status;
    field("detail-kind").textContent = kindLabel(values.kind);
    field("detail-assignee").textContent = values.assignee;
    field("detail-due").textContent = values.due ?? "なし";
    field("detail-depends-on").textContent =
      values.depends_on.length === 0 ? "なし" : values.depends_on.map((id) => `#${id}`).join(", ");
    field("detail-labels").replaceChildren(values.labels.length === 0 ? "なし" : labelChips(values.labels));
  }

  // Puts `values` (the task as opened) in the edit form, with no reason.
  function fillForm(values) {
    field("edit-title").value = values.title;
    field("edit-status").value = values.status;
    field("edit-kind").value = values.kind;
    field("edit-assignee").value = values.assignee;
    field("edit-due").value = values.due ?? "";
    field("edit-depends-on").value = values.depends_on.join(", ");
    labels.reset(values.labels);
    field("edit-body").value = values.body;
    field("edit-reason").value = "";
  }

  // Shows the edit form (true) or the task to read (false).
  function setEditing(editing) {
    field("detail-view").hidden = editing;
    field("detail-edit").hidden = editing;
    field("edit-form").hidden = !editing;
  }

  // Hides the panel.
  function close() {
    generation++;
    current = null;
    panel.hidden = true;
  }

  // Sends the fields changed from when the task was opened; sends nothing if none changed.
  function save() {
    const dependsOn = parseDependencies(field("edit-depends-on").value);
    if (dependsOn === null) throw new Error("依存先は , 区切りの ID にしてください");
    const values = {
      title: field("edit-title").value,
      status: field("edit-status").value,
      kind: field("edit-kind").value,
      assignee: field("edit-assignee").value,
      due: field("edit-due").value || null,
      depends_on: dependsOn,
      labels: labels.selected(),
      body: field("edit-body").value,
    };
    const changed = changedFields(current.initial, values);
    if (Object.keys(changed).length === 0) return Promise.resolve();
    const reason = field("edit-reason").value.trim();
    return editTask(current.id, { version: current.version, ...changed, ...(reason ? { reason } : {}) });
  }

  field("edit-form").addEventListener("submit", (event) => {
    event.preventDefault();
    run(save);
  });
  field("log-form").addEventListener("submit", (event) => {
    event.preventDefault();
    run(() => logTask(current.id, current.version, field("log-content").value));
  });
  field("done-form").addEventListener("submit", (event) => {
    event.preventDefault();
    run(async () => {
      await closeTask(current.id, current.version, "done", field("done-reason").value.trim());
      close();
    });
  });
  field("detail-close").addEventListener("click", close);
  field("detail-edit").addEventListener("click", () => setEditing(true));
  // Sends nothing: puts back the values of the task as opened and shows it to read.
  field("edit-cancel").addEventListener("click", () => {
    fillForm(current.initial);
    setEditing(false);
  });

  return {
    open,
    close,
    // Reads the open task again (discarding what was typed); does nothing when closed.
    reload: () => (current === null ? Promise.resolve() : open(current.id)),
  };
}

// Wires the labels field: the chips of the labels picked (`chips`) and the popup that picks them (`menu`, a
// `details.menu`), which reads GET /api/labels each time it opens. Returns {reset(names), selected()}: what is
// picked is kept here until the form is saved. Labels already on the task keep their order; new ones follow in
// the order picked.
function createLabelField(menu, chips, showError) {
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
  }

  menu.addEventListener("toggle", () => {
    if (!menu.open) return;
    getLabels()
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
