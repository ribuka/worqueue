// Shows one task in the side panel, first to read (its fields, and its body and history as HTML) and on 編集 as
// a form; sends its edits (its dependencies and labels picked in popups, its links as rows), history entries, and
// its closing (done or canceled) and reopening, and asks the server to open its local links and its labels'. Also
// shows the draft of a new task made from one (the same form, filled with its fields) and creates it.

import { addTask, closeTask, editTask, getLabels, getQueue, getTask, logTask, openLabelLink, openLink } from "./api.js";
import { createDependencyPicker, dependencyChips, dependencyText } from "./dependencies.js";
import { createLabelPanel } from "./labelpanel.js";
import { createLabelPicker, labelChips } from "./labels.js";
import { createLinkRows, showLinks } from "./links.js";
import { kindLabel } from "./queue.js";
import { closedName, isClosed, statusText } from "./status.js";
import { wireTaskMenu } from "./taskmenu.js";

// The status a reopened task gets (the server puts it at the bottom of the queue).
const REOPENED = "todo";
// The status of the draft of a new task, whatever that of the task it is made from.
const DRAFTED = "todo";

// Returns the text of a status in the panel: an open one as it is, a closed one with its mark and its word, e.g.
// "✓ done（完了）".
export function detailStatusText(status) {
  return isClosed(status) ? `${statusText(status)}（${closedName(status)}）` : status;
}

// Returns the fields of `values` that differ from `initial`, comparing lists by their items.
export function changedFields(initial, values) {
  const changed = {};
  for (const [name, value] of Object.entries(values)) {
    if (JSON.stringify(value) !== JSON.stringify(initial[name])) changed[name] = value;
  }
  return changed;
}

// Returns the fields of a task as the edit form takes them, with its body.
function formFields(task, body) {
  return {
    title: task.title,
    status: task.status,
    kind: task.kind,
    assignee: task.assignee,
    due: task.due,
    depends_on: task.depends_on,
    labels: task.labels,
    links: task.links,
    body,
  };
}

// Returns the panel's controller: open(id), openDraft(id), reload(), close(), and the forms' handlers.
// `run(action)` runs a write and refreshes the page, `showError(message)` shows an error; app.js gives them.
export function createDetail(run, showError) {
  const panel = document.getElementById("detail");
  const field = (id) => document.getElementById(id);
  let current = null; // the task shown: {id, version, initial, dependsOn}
  let draft = null; // the draft shown instead: {basedOn}
  // Counts opens and closes: a response read for an earlier one is dropped.
  let generation = 0;
  const labels = createLabelField(field("edit-labels-menu"), field("edit-labels-chips"), showError);
  const dependencies = createDependencyField(field("edit-depends-menu"), field("edit-depends-chips"), showError);
  const links = createLinkRows(field("edit-links"), field("add-link"));
  // Opening a label's link writes nothing, so the page is not read again (that would close the label panel).
  const labelPanel = createLabelPanel({
    load: getLabels,
    onOpen: (name, version, index, action) =>
      openLabelLink(name, version, index, action).then(
        () => showError(null),
        (error) => showError(error.message),
      ),
    onError: (error) => showError(error.message),
  });

  // Shows the task in the panel to read, keeping nothing typed before; does nothing if another task was opened,
  // or the panel closed, while it was being read.
  async function open(id) {
    const mine = ++generation;
    const { task, body, version, body_html: bodyHtml, history_html: historyHtml, dependencies: dependsOn } =
      await getTask(id);
    if (mine !== generation) return;
    const initial = formFields(task, body);
    draft = null;
    current = { id, version, initial, dependsOn };
    field("detail-title").textContent = `${task.id} ${task.title}`;
    showFields(initial, dependsOn);
    if (body === "") {
      const none = document.createElement("p");
      none.className = "muted";
      none.textContent = "本文はありません";
      field("detail-body").replaceChildren(none);
    } else {
      field("detail-body").innerHTML = bodyHtml;
    }
    field("history").innerHTML = historyHtml;
    fillForm(initial, dependsOn, id);
    field("log-content").value = "";
    field("close-reason").value = "";
    const closed = isClosed(task.status);
    field("close-form").hidden = closed;
    field("reopen").hidden = !closed;
    setMode("view");
    panel.hidden = false;
  }

  // Shows, in place of what the panel showed, the draft of a new task made from task `id` (open or closed): the edit
  // form with all its fields and the status todo. Does nothing if another task or draft was opened, or the panel
  // closed, while it was being read.
  async function openDraft(id) {
    const mine = ++generation;
    const { task, body, dependencies: dependsOn } = await getTask(id);
    if (mine !== generation) return;
    current = null;
    draft = { basedOn: id };
    field("detail-title").textContent = `新しいタスク（${id} をもとに）`;
    fillForm({ ...formFields(task, body), status: DRAFTED }, dependsOn, null);
    setMode("draft");
    panel.hidden = false;
  }

  // Shows the fields of the task in the reading mode, its dependencies ([{id, title}]) with their titles.
  function showFields(values, dependsOn) {
    const status = field("detail-status");
    status.className = `status-${values.status}`;
    status.textContent = detailStatusText(values.status);
    field("detail-kind").textContent = kindLabel(values.kind);
    field("detail-assignee").textContent = values.assignee;
    field("detail-due").textContent = values.due ?? "なし";
    field("detail-depends-on").textContent =
      dependsOn.length === 0 ? "なし" : dependsOn.map(dependencyText).join(", ");
    field("detail-labels").replaceChildren(values.labels.length === 0 ? "なし" : labelPanel.chips(values.labels));
    showLinks(field("detail-links"), values.links, (index, action) =>
      run(() => openLink(current.id, current.version, index, action)),
    );
  }

  // Puts `values` (the task as opened, or the draft) in the edit form, with no reason; `self` is the ID of the task,
  // which its dependencies cannot pick (null for a draft). A closed task's status is shown as text instead of the
  // choice of the open statuses: it changes only by 開き直す.
  function fillForm(values, dependsOn, self) {
    field("edit-title").value = values.title;
    const closed = isClosed(values.status);
    field("edit-status").hidden = closed;
    field("edit-status").value = closed ? "" : values.status;
    field("edit-status-closed").hidden = !closed;
    field("edit-status-closed").textContent = closed ? detailStatusText(values.status) : "";
    field("edit-kind").value = values.kind;
    field("edit-assignee").value = values.assignee;
    field("edit-due").value = values.due ?? "";
    dependencies.reset(dependsOn, self);
    labels.reset(values.labels);
    links.reset(values.links);
    field("edit-body").value = values.body;
    field("edit-reason").value = "";
  }

  // Shows the task to read ("view"), its edit form ("edit"), or the draft of a new task ("draft": the edit form
  // without the reason, sent by 作成, and nothing of a task that does not exist yet: no 編集, ⋯, or history).
  function setMode(mode) {
    const isDraft = mode === "draft";
    field("detail-view").hidden = mode !== "view";
    field("detail-edit").hidden = mode !== "view";
    field("detail-menu").hidden = mode !== "view";
    field("detail-menu").open = false;
    field("edit-form").hidden = mode === "view";
    field("edit-reason-field").hidden = isDraft;
    field("edit-save").textContent = isDraft ? "作成" : "保存";
    field("detail-record").hidden = isDraft;
  }

  // Hides the panel, discarding a draft.
  function close() {
    generation++;
    current = null;
    draft = null;
    panel.hidden = true;
  }

  // Returns the values of the edit form, its status included.
  function formValues() {
    return {
      title: field("edit-title").value,
      status: field("edit-status").value,
      kind: field("edit-kind").value,
      assignee: field("edit-assignee").value,
      due: field("edit-due").value || null,
      depends_on: dependencies.selected().map((dependency) => dependency.id),
      labels: labels.selected(),
      links: links.values(),
      body: field("edit-body").value,
    };
  }

  // Sends the fields changed from when the task was opened (never the status of a closed task); sends nothing if none
  // changed.
  function save() {
    const { status, ...values } = formValues();
    if (!isClosed(current.initial.status)) values.status = status;
    const changed = changedFields(current.initial, values);
    if (Object.keys(changed).length === 0) return Promise.resolve();
    const reason = field("edit-reason").value.trim();
    return editTask(current.id, { version: current.version, ...changed, ...(reason ? { reason } : {}) });
  }

  // Creates the task of the draft from all the fields of the form, and shows it to read unless another task or draft
  // was opened, or the panel closed, while it was being created. A refused one (400) leaves the draft as typed.
  async function create() {
    const mine = generation;
    const { task } = await addTask({ ...formValues(), based_on: draft.basedOn });
    if (mine === generation) await open(task.id);
  }

  field("edit-form").addEventListener("submit", (event) => {
    event.preventDefault();
    run(draft === null ? save : create);
  });
  field("log-form").addEventListener("submit", (event) => {
    event.preventDefault();
    run(() => logTask(current.id, current.version, field("log-content").value));
  });
  // Closes the task as done (完了にする, and Enter in the reason) or canceled (中止にする); the panel stays open.
  field("close-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const status = event.submitter?.id === "close-cancel" ? "canceled" : "done";
    run(() => closeTask(current.id, current.version, status, field("close-reason").value.trim()));
  });
  field("reopen").addEventListener("click", () =>
    run(() => editTask(current.id, { version: current.version, status: REOPENED })),
  );
  field("detail-close").addEventListener("click", close);
  field("detail-edit").addEventListener("click", () => setMode("edit"));
  wireTaskMenu(field("detail-menu"), () => openDraft(current.id).catch((error) => showError(error.message)));
  // Sends nothing: discards a draft (closing the panel), or puts back the values of the task as opened and shows it
  // to read.
  field("edit-cancel").addEventListener("click", () => {
    if (draft !== null) {
      close();
      return;
    }
    fillForm(current.initial, current.dependsOn, current.id);
    setMode("view");
  });

  return {
    open,
    openDraft,
    close,
    // Reads the open task again (discarding what was typed); does nothing when closed or showing a draft, which
    // stays as typed (it has no task to read).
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

// Wires the dependencies field: the chips of the dependencies picked (`chips`) and the popup that picks them
// (`menu`, a `details.menu`), which reads GET /api/queue each time it opens. Returns {reset(dependencies, self),
// selected()}: what is picked ([{id, title, status}]) is kept here until the form is saved. Dependencies already
// on the task keep their order; new ones follow in the order picked.
function createDependencyField(menu, chips, showError) {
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
