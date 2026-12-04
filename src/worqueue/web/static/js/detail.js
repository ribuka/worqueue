// Shows one task in the side panel, first to read (its fields, and its body and history as HTML) and on 編集 as
// a form; sends its edits (its dependencies and labels picked in popups, its links as rows), history entries, and
// its closing (done or canceled) and reopening, and asks the server to open its local links and its labels'. Also
// shows the draft of a new task, empty (on 追加 of the top bar) or made from one (the same form, filled with its
// fields), and creates it. Its bucket is typed, with the buckets of GET /api/buckets offered (read on each entry
// into the form). Tells what is typed and not saved (by the color of 保存), and asks before discarding it.
// A checkbox of a task list in the body sends the body with that item checked or unchecked. The body is typed in an
// editor (bodyeditor.js) with its format bar (formatbar.js), the paste with formats (richpaste.js), and its context
// menu (bodymenu.js). Images pasted or dropped into it are sent with the body (images.js), and an image shown is
// opened in a new tab when clicked. A table of the body is edited in the table
// dialog (bodytables.js): into the body field, or saved at once when shown.

import {
  addTask,
  closeTask,
  editTask,
  getBuckets,
  getLabels,
  getQueue,
  getTask,
  logTask,
  openLabelLink,
  openLink,
} from "./api.js";
import { createBodyEditor } from "./bodyeditor.js";
import { createBodyMenu } from "./bodymenu.js";
import { addTableButtons, wireBodyTables } from "./bodytables.js";
import { createDependencyPicker, dependencyChips, dependencyText } from "./dependencies.js";
import { NO_BUCKET } from "./filter.js";
import { createFormatBar } from "./formatbar.js";
import { createImageInput, showImagesOnClick } from "./images.js";
import { createLabelPanel } from "./labelpanel.js";
import { createLabelPicker, labelChips, withLabelColors } from "./labels.js";
import { createLinkRows, showLinks } from "./links.js";
import { kindLabel } from "./queue.js";
import { wireRichPaste } from "./richpaste.js";
import { closedName, isClosed, statusText } from "./status.js";
import { confirmBeforeUnload, confirmDiscard } from "./unsaved.js";

// The status a reopened task gets (the server puts it at the bottom of the queue).
const REOPENED = "todo";
// The status of the draft of a new task, whatever that of the task it is made from.
const DRAFTED = "todo";
// The fields of an empty draft (on 追加): the defaults of `wq add` but the kind, which a choice needs.
const EMPTY_DRAFT = {
  title: "",
  status: DRAFTED,
  kind: "implement",
  bucket: null,
  assignee: "me",
  due: null,
  labels: [],
  links: [],
  body: "",
};
// The names on the screen of the fields of the edit form, in the order the unsaved ones are named.
const FIELD_NAMES = {
  title: "タイトル",
  status: "状態",
  kind: "種別",
  bucket: "バケット",
  assignee: "担当",
  due: "期限",
  depends_on: "依存先",
  labels: "ラベル",
  links: "リンク",
  body: "本文",
};
// The name of an unsaved entry of the history, and that of a draft (always unsaved: it is no task yet).
const LOG_NAME = "履歴の追記";
const DRAFT_NAME = "新しいタスク";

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

// The mark of a task list item: [ ], [x] or [X].
const TASK_BOX = /\[[ xX]\]/;

// Returns `body` with the first mark of a task list item on its line `line` (from 0) toggled: [ ] to [x], [x] and [X]
// to [ ]. Null when there is no such line or mark.
export function toggleTaskBox(body, line) {
  const lines = body.split("\n");
  if (!(line in lines) || !TASK_BOX.test(lines[line])) return null;
  lines[line] = lines[line].replace(TASK_BOX, (mark) => (mark === "[ ]" ? "[x]" : "[ ]"));
  return lines.join("\n");
}

// Returns the fields of a task as the edit form takes them, with its body.
function formFields(task, body) {
  return {
    title: task.title,
    status: task.status,
    kind: task.kind,
    bucket: task.bucket,
    assignee: task.assignee,
    due: task.due,
    depends_on: task.depends_on,
    labels: task.labels,
    links: task.links,
    body,
  };
}

// Returns the panel's controller: open(id), openDraft(id), openNew(), expand() (#detail-expand, wired by app.js),
// reloadUnlessUnsaved(), closeAfterAsking() (also used by app.js when the view changes), and the forms' handlers.
// `run(action, reloadDetail)` runs a write and refreshes the page, reading the panel by `reloadDetail`;
// `showError(message)` shows an error; app.js gives them.
export function createDetail(run, showError) {
  const panel = document.getElementById("detail");
  const field = (id) => document.getElementById(id);
  let current = null; // the task shown: {id, version, initial, dependsOn}
  let draft = null; // the draft shown instead: {basedOn} (null for an empty draft)
  // Whether the panel open (a task or a draft) is folded away by 畳む: hidden, with all it shows and all typed kept,
  // until #detail-expand, or the user opening a task or a draft, shows it again. Reads and writes keep it folded.
  let collapsed = false;
  // Where the panel was scrolled when folded, put back when it is shown again (a hidden element may lose it).
  let foldedScroll = 0;
  // Counts opens and closes: a response read for an earlier one is dropped.
  let generation = 0;
  // Counts the writes of the panel running (from its asking): a checkbox of the body does nothing while any runs.
  let writes = 0;
  const labels = createLabelField(field("edit-labels-menu"), field("edit-labels-chips"), showError, drawSave);
  const dependencies = createDependencyField(
    field("edit-depends-menu"),
    field("edit-depends-chips"),
    showError,
    drawSave,
  );
  const links = createLinkRows(field("edit-links"), field("add-link"), drawSave);
  const bodyEditor = createBodyEditor(field("edit-body"), { label: "edit-body-label" });
  createFormatBar(field("format-bar"), bodyEditor, field("edit-body"));
  // The images' paste is added first: the editor runs the handlers of a paste in the order they were added.
  const images = createImageInput(bodyEditor, showError);
  wireRichPaste(bodyEditor);
  const bodyMenu = createBodyMenu(bodyEditor, images, showError);
  const bucketOptions = createBucketOptions(field("bucket-options"), showError);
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

  // Shows the task in the panel to read, keeping nothing typed before, at the panel's top unless it is the task shown;
  // does nothing if another task was opened, or the panel closed, while it was being read, or if `keep()` is true once
  // it has been read.
  async function open(id, keep = () => false) {
    const mine = ++generation;
    const { task, body, version, body_html: bodyHtml, history_html: historyHtml, dependencies: dependsOn } =
      await getTask(id);
    if (mine !== generation || keep()) return;
    const initial = formFields(task, body);
    // A reading again of the task shown (after a write) keeps where the panel was scrolled; another task starts at
    // the panel's top.
    const again = current?.id === id;
    draft = null;
    current = { id, version, initial, dependsOn };
    // The title, then the ID after it in gray and smaller (as GitHub's issues): the ID matters less than the title.
    const number = document.createElement("span");
    number.className = "detail-id";
    number.textContent = `#${task.id}`;
    field("detail-title").replaceChildren(task.title, " ", number);
    showFields(initial, dependsOn);
    if (body === "") {
      const none = document.createElement("p");
      none.className = "muted";
      none.textContent = "本文はありません";
      field("detail-body").replaceChildren(none);
    } else {
      field("detail-body").innerHTML = bodyHtml;
      addTableButtons(field("detail-body"));
    }
    field("history").innerHTML = historyHtml;
    // The history and its log form are folded when another task is opened, and kept as they were on a reading again
    // (to see a line logged).
    if (!again) field("history-section").open = false;
    fillForm(initial, dependsOn, id);
    field("log-content").value = "";
    field("close-reason").value = "";
    const closed = isClosed(task.status);
    field("close-form").hidden = closed;
    field("reopen").hidden = !closed;
    setMode("view");
    panel.hidden = collapsed;
    if (!again) scrollToTop();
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
    panel.hidden = collapsed;
    scrollToTop();
  }

  // Shows, in place of what the panel showed, an empty draft of a new task (EMPTY_DRAFT) with the focus on the title.
  function openNew() {
    generation++;
    current = null;
    draft = { basedOn: null };
    field("detail-title").textContent = DRAFT_NAME;
    fillForm(EMPTY_DRAFT, [], null);
    setMode("draft");
    panel.hidden = collapsed;
    scrollToTop();
    field("edit-title").focus();
  }

  // Puts the panel at its top, also where it is shown again at when folded.
  function scrollToTop() {
    panel.scrollTop = 0;
    foldedScroll = 0;
  }

  // Folds the panel open away (畳む): hides it, keeping what it shows and all typed, and closes its popups; the focus
  // goes to #detail-expand, which shows it again.
  function collapse() {
    foldedScroll = panel.scrollTop;
    for (const menu of panel.querySelectorAll("details.menu[open]")) menu.open = false;
    setCollapsed(true);
    panel.hidden = true;
    field("detail-expand").focus();
  }

  // Shows the folded panel again as it was (#detail-expand), with the focus on 畳む; does nothing unless folded.
  function expand() {
    if (!collapsed) return;
    unfold();
    field("detail-collapse").focus();
  }

  // Shows the folded panel again where it was scrolled; does nothing unless folded.
  function unfold() {
    if (!collapsed) return;
    setCollapsed(false);
    panel.hidden = false;
    panel.scrollTop = foldedScroll;
  }

  // Keeps whether the panel is folded; #detail-expand can be pressed only while it is.
  function setCollapsed(value) {
    collapsed = value;
    field("detail-expand").disabled = !value;
  }

  // Shows the fields of the task in the reading mode, its dependencies ([{id, title}]) with their titles.
  function showFields(values, dependsOn) {
    const status = field("detail-status");
    status.className = `status-${values.status}`;
    status.textContent = detailStatusText(values.status);
    field("detail-kind").textContent = kindLabel(values.kind);
    field("detail-bucket").textContent = values.bucket ?? NO_BUCKET;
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
    field("edit-bucket").value = values.bucket ?? "";
    field("edit-assignee").value = values.assignee;
    field("edit-due").value = values.due ?? "";
    dependencies.reset(dependsOn, self);
    labels.reset(values.labels);
    links.reset(values.links);
    bodyMenu.reset();
    bodyEditor.setValue(values.body);
    images.reset();
    field("edit-reason").value = "";
  }

  // Shows the task to read ("view"), its edit form ("edit"), or the draft of a new task ("draft": the edit form
  // without the reason, sent by 作成, and nothing of a task that does not exist yet: no 編集, このタスクをもとに作る, or history).
  // The form reads the buckets it offers each time it is shown.
  function setMode(mode) {
    if (mode !== "view") bucketOptions.load();
    const isDraft = mode === "draft";
    field("detail-view").hidden = mode !== "view";
    field("detail-edit").hidden = mode !== "view";
    field("detail-base").hidden = mode !== "view";
    field("edit-form").hidden = mode === "view";
    field("edit-reason-field").hidden = isDraft;
    field("edit-save").textContent = isDraft ? "作成" : "保存";
    field("detail-record").hidden = isDraft;
    drawSave();
  }

  // Draws 保存 (作成 of a draft): dirty and enabled while the edit form has unsaved changes (a draft always has),
  // disabled otherwise.
  function drawSave() {
    const dirty = draft !== null || (current !== null && Object.keys(editedFields()).length > 0);
    field("edit-save").classList.toggle("dirty", dirty);
    field("edit-save").disabled = !dirty;
  }

  // Returns the fields of the edit form changed from when the task was opened (never the status of a closed task).
  function editedFields() {
    const { status, ...values } = formValues();
    if (!isClosed(current.initial.status)) values.status = status;
    return changedFields(current.initial, values);
  }

  // Returns the names of what is typed and not saved: the draft as a whole, or the changed fields of the edit form
  // and the entry of the history (unless only spaces). The reason alone is not: it is only sent with changes.
  // Empty when nothing is unsaved.
  function unsavedFields() {
    if (draft !== null) return [DRAFT_NAME];
    if (current === null) return [];
    const edited = editedFields();
    const names = Object.keys(FIELD_NAMES)
      .filter((name) => name in edited)
      .map((name) => FIELD_NAMES[name]);
    if (field("log-content").value.trim() !== "") names.push(LOG_NAME);
    return names;
  }

  // Returns a Promise of whether to go on with something that discards the unsaved fields but those `kept`: true
  // when there are none, else the answer of the dialog (see confirmDiscard for `options`).
  async function mayDiscard(kept = [], options = {}) {
    const lost = unsavedFields().filter((name) => !kept.includes(name));
    return lost.length === 0 || confirmDiscard(lost, options);
  }

  // Runs a write of the panel that sends the unsaved fields `sent`, after asking when the others would be lost by
  // the reading after it; then reads the panel by `reloadDetail`: by default again whatever was typed (the write was
  // made from the panel).
  async function write(action, sent, reloadDetail = reload) {
    writes++;
    try {
      if (await mayDiscard(sent)) await run(action, reloadDetail);
    } finally {
      writes--;
    }
  }

  // Sends the body with the task list item of the checkbox `box` (its line in `data-line`) checked or unchecked;
  // the box is drawn again by the reading after the write. Does nothing while a write runs.
  function toggleBox(box) {
    if (writes > 0) return;
    const body = toggleTaskBox(current.initial.body, Number(box.dataset.line));
    if (body !== null) write(() => editTask(current.id, { version: current.version, body }), []);
  }

  // Reads the open task again (discarding what was typed); does nothing when closed or showing a draft, which
  // stays as typed (it has no task to read).
  function reload() {
    return current === null ? Promise.resolve() : open(current.id);
  }

  // Hides the panel, discarding a draft; a folded panel is closed too (#detail-expand can no longer show it).
  function close() {
    generation++;
    current = null;
    draft = null;
    setCollapsed(false);
    foldedScroll = 0;
    panel.hidden = true;
    bodyMenu.reset();
  }

  // Returns the values of the edit form, its status included.
  function formValues() {
    return {
      title: field("edit-title").value,
      status: field("edit-status").value,
      kind: field("edit-kind").value,
      bucket: field("edit-bucket").value.trim() || null,
      assignee: field("edit-assignee").value,
      due: field("edit-due").value || null,
      depends_on: dependencies.selected().map((dependency) => dependency.id),
      labels: labels.selected(),
      links: links.values(),
      body: bodyEditor.value,
    };
  }

  // Returns `fields` with the images their body refers to, if any.
  function withImages(fields) {
    const sent = "body" in fields ? images.sent(fields.body) : [];
    return sent.length === 0 ? fields : { ...fields, images: sent };
  }

  // Sends the fields changed from when the task was opened (保存 is disabled while none are).
  function save() {
    const reason = field("edit-reason").value.trim();
    const fields = withImages(editedFields());
    return editTask(current.id, { version: current.version, ...fields, ...(reason ? { reason } : {}) });
  }

  // Creates the task of the draft from all the fields of the form (the bucket only when typed), and shows it to read
  // unless another task or draft was opened, or the panel closed, while it was being created. A refused one (400)
  // leaves the draft as typed.
  async function create() {
    const mine = generation;
    const basedOn = draft.basedOn === null ? {} : { based_on: draft.basedOn };
    const { bucket, ...values } = formValues();
    const { task } = await addTask({ ...withImages(values), ...(bucket === null ? {} : { bucket }), ...basedOn });
    if (mine === generation) await open(task.id);
  }

  // Reads the open task again after a write from outside the panel, unless something typed is unsaved, before the
  // read or once it is answered (it may be typed meanwhile): that stays with the version it was opened at (a later
  // 保存 is refused by 409 if the task's file has changed).
  function reloadUnlessUnsaved() {
    const unsaved = () => unsavedFields().length > 0;
    return current === null || unsaved() ? Promise.resolve() : open(current.id, unsaved);
  }

  // Opens task `id` (or the draft of a new task made from it) in place of what the panel shows, after asking when
  // something typed would be lost; also when it is the task shown, which is read again. A folded panel is shown
  // again once asked (the user wants to see what they open); 編集に戻る leaves it folded.
  async function openAfterAsking(id) {
    if (!(await mayDiscard())) return;
    unfold();
    await open(id);
  }
  async function openDraftAfterAsking(id) {
    if (!(await mayDiscard())) return;
    unfold();
    await openDraft(id);
  }
  // Opens an empty draft in place of what the panel shows, after asking as openAfterAsking does (a draft shown is
  // always unsaved).
  async function openNewAfterAsking() {
    if (!(await mayDiscard())) return;
    unfold();
    openNew();
  }

  // Closes the panel after asking when something typed would be lost; returns a Promise of whether it was closed
  // (false: 編集に戻る, which leaves the panel as it is). True at once when nothing is unsaved (or it is closed).
  async function closeAfterAsking() {
    if (!(await mayDiscard())) return false;
    close();
    return true;
  }

  for (const type of ["input", "change"]) field("edit-form").addEventListener(type, drawSave);
  field("edit-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (draft === null) write(save, Object.values(FIELD_NAMES));
    // A task opened while the draft is created (create() does not replace it) is read only when nothing typed in it
    // would be lost, as after a write from outside the panel.
    else write(create, [DRAFT_NAME], reloadUnlessUnsaved);
  });
  field("log-form").addEventListener("submit", (event) => {
    event.preventDefault();
    write(() => logTask(current.id, current.version, field("log-content").value), [LOG_NAME]);
  });
  // Closes the task as done (完了にする, and Enter in the reason) or canceled (中止にする); the panel stays open.
  field("close-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const status = event.submitter?.id === "close-cancel" ? "canceled" : "done";
    write(() => closeTask(current.id, current.version, status, field("close-reason").value.trim()), []);
  });
  field("reopen").addEventListener("click", () =>
    write(() => editTask(current.id, { version: current.version, status: REOPENED }), []),
  );
  field("detail-collapse").addEventListener("click", collapse);
  field("detail-close").addEventListener("click", closeAfterAsking);
  field("detail-edit").addEventListener("click", () => setMode("edit"));
  field("detail-body").addEventListener("click", (event) => {
    const box = event.target.closest("input.task-list-item-checkbox[data-line]");
    if (box === null) return;
    event.preventDefault();
    toggleBox(box);
  });
  showImagesOnClick(field("detail-body"));
  // A table shown is saved at once (as a checkbox of the body), from the body as the task was opened.
  wireBodyTables({
    editor: bodyEditor,
    button: field("edit-table"),
    shown: field("detail-body"),
    shownTask: () =>
      writes > 0 || current === null ? null : { id: current.id, version: current.version, body: current.initial.body },
    saveBody: (task, body) => write(() => editTask(task.id, { version: task.version, body }), []),
    showError,
  });
  showImagesOnClick(field("history"));
  field("detail-base").addEventListener("click", () =>
    openDraftAfterAsking(current.id).catch((error) => showError(error.message)),
  );
  // Sends nothing: discards a draft (closing the panel), or puts back the values of the task as opened and shows it
  // to read; asks first when that discards unsaved changes (the entry of the history typed stays).
  field("edit-cancel").addEventListener("click", async () => {
    if (!(await mayDiscard([LOG_NAME], { cancel: true }))) return;
    if (draft !== null) {
      close();
      return;
    }
    fillForm(current.initial, current.dependsOn, current.id);
    setMode("view");
  });

  confirmBeforeUnload(() => unsavedFields().length > 0);

  return {
    open: openAfterAsking,
    openDraft: openDraftAfterAsking,
    openNew: openNewAfterAsking,
    expand,
    closeAfterAsking,
    reloadUnlessUnsaved,
  };
}

// Wires the buckets offered to the bucket field (`datalist`) and returns {load()}, which reads GET /api/buckets and
// lists their names in their order. Only the latest read is drawn; one that fails shows its error and offers none
// (the field still takes any name).
function createBucketOptions(datalist, showError) {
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
function createLabelField(menu, chips, showError, onPick) {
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

// Wires the dependencies field: the chips of the dependencies picked (`chips`) and the popup that picks them
// (`menu`, a `details.menu`), which reads GET /api/queue each time it opens. Returns {reset(dependencies, self),
// selected()}: what is picked ([{id, title, status}]) is kept here until the form is saved. Dependencies already
// on the task keep their order; new ones follow in the order picked. `onPick()` is called after each change of what
// is picked.
function createDependencyField(menu, chips, showError, onPick) {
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
