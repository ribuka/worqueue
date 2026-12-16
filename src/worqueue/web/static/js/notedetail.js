// Shows one note in its side panel (#note-detail), placed and folded as the task's: first to read (its fields, its
// tasks to open, its links to open, and its body as HTML) and on 編集 as a form; sends its edits, its archiving and
// unarchiving, and its deletion (after asking). Also shows the empty draft of a new note (on 追加 of the notes view)
// and creates it. Tells what is typed and not saved (by whether 保存 can be pressed), and asks before discarding it;
// 保存 shows its write in progress and tells when it succeeded (busy.js), as the task's. The body is typed in the body
// field (bodyfield.js), as a task's; a checkbox or a table of the body shown is saved at once.

import { addNote, deleteNote, editNote, getNote, getNotes, getQueue, openNoteLink } from "./api.js";
import { createBodyField } from "./bodyfield.js";
import { addTableButtons, wireBodyTables } from "./bodytables.js";
import { createBusy } from "./busy.js";
import { confirmAction } from "./confirm.js";
import { changedFields, toggleTaskBox } from "./detail.js";
import { createBucketField, createDependencyField, createLabelField } from "./editfields.js";
import { NO_BUCKET, NO_NOTE_FILTER } from "./filter.js";
import { showImagesOnClick } from "./images.js";
import { labelChips } from "./labels.js";
import { createLinkRows, showLinks } from "./links.js";
import { archivedMark } from "./notes.js";
import { createPanelFold } from "./panelfold.js";
import { selectAllWithin } from "./selectwithin.js";
import { statusText } from "./status.js";
import { confirmBeforeUnload, confirmDiscard } from "./unsaved.js";

// The names on the screen of the fields of the edit form, in the order the unsaved ones are named.
const FIELD_NAMES = {
  title: "タイトル",
  date: "日付",
  people: "人",
  bucket: "バケット",
  labels: "ラベル",
  tasks: "タスク",
  links: "リンク",
  body: "本文",
};
// The name of a draft (always unsaved: it is no note yet).
const DRAFT_NAME = "新しいメモ";

// Returns the time now in the local time as YYYY-MM-DDTHH:MM:SS (24-hour), as the server writes a note's time.
function localTime() {
  const now = new Date();
  const two = (n) => String(n).padStart(2, "0");
  const date = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
  return `${date}T${two(now.getHours())}:${two(now.getMinutes())}:${two(now.getSeconds())}`;
}

// Returns the fields of an empty draft (on 追加) opened at `time` (YYYY-MM-DDTHH:MM:SS): the title `<time>_` to type
// on from, the date of `time`.
function emptyDraft(time) {
  const date = time.slice(0, 10);
  return { title: `${time}_`, date, people: [], bucket: null, labels: [], tasks: [], links: [], body: "" };
}

// Returns the fields of a note as the edit form takes them (its tasks by their IDs), with its body.
function formFields(note, body) {
  const { title, date, people, bucket, labels, tasks, links } = note;
  return { title, date, people, bucket, labels, tasks, links, body };
}

// Returns the panel's controller: open(id), openNew(), shown(), mayDiscard(), closeAfterAsking(), expand(), and
// reloadUnlessUnsaved(). `run(action, reloadDetail)` runs a write and refreshes the page, reading the panel by
// `reloadDetail`; `showError(message)` shows an error; `onShown(id)` runs whenever the note shown changes (null for a
// draft or none); `onOpenTask(id)` opens a task of the note (closing this panel); `onMakeTask(note)` opens the draft of
// a task made from the note shown ({id, bucket, labels}). app.js gives them.
export function createNoteDetail({ run, showError, onShown, onOpenTask, onMakeTask }) {
  const panel = document.getElementById("note-detail");
  const field = (id) => document.getElementById(id);
  let current = null; // the note shown: {id, version, archived, initial, tasks}
  let draft = false; // whether the draft of a new note is shown instead
  let draftTime = ""; // the time the draft was opened (YYYY-MM-DDTHH:MM:SS), its title first `<draftTime>_`
  // Counts opens and closes: a response read for an earlier one is dropped.
  let generation = 0;
  // Counts the writes of the panel running (from its asking): a checkbox of the body does nothing while any runs.
  let writes = 0;
  // 保存 (作成 of a draft) and キャンセル of the edit form: both disabled while 保存 runs.
  const busy = createBusy(["note-save", "note-cancel"].map(field), drawSave);
  const fold = createPanelFold(panel, {
    collapseButton: field("note-collapse"),
    expandButton: field("detail-expand"),
    unsaved: () => unsavedFields().length > 0,
  });
  const people = createPeopleField(
    field("note-edit-person"),
    field("note-add-person"),
    field("note-edit-people"),
    drawSave,
  );
  const peopleOptions = createPeopleOptions(field("note-people-options"), showError);
  const labelsMenu = field("note-edit-labels-menu");
  const labels = createLabelField(labelsMenu, field("note-edit-labels-chips"), showError, drawSave);
  const tasksMenu = field("note-edit-tasks-menu");
  const tasks = createDependencyField(tasksMenu, field("note-edit-tasks-chips"), showError, drawSave);
  const links = createLinkRows(field("note-edit-links"), field("note-add-link"), drawSave);
  const {
    editor: bodyEditor,
    images,
    menu: bodyMenu,
    tableButton,
    focusAtStart: focusBodyAtStart,
  } = createBodyField({
    host: field("note-edit-body"),
    bar: field("note-format-bar"),
    label: "note-edit-body-label",
    showError,
  });
  const bucketField = createBucketField(
    field("note-edit-bucket-menu"),
    field("note-edit-bucket-chips"),
    showError,
    drawSave,
  );

  // Keeps the note shown (null for a draft or none) and tells app.js when it changes.
  function setCurrent(next) {
    const before = current?.id ?? null;
    current = next;
    if ((next?.id ?? null) !== before) onShown(next?.id ?? null);
  }

  // Shows the note in the panel to read, keeping nothing typed before, at the panel's top unless it is the note shown.
  // Does nothing if another note or the draft was opened, or the panel closed, while it was being read, or if `keep()`
  // is true once it has been read. A note that cannot be read (none of that ID) closes the panel and throws its error.
  async function open(id, keep = () => false) {
    const mine = ++generation;
    let read;
    try {
      read = await getNote(id);
    } catch (error) {
      if (mine === generation) close();
      throw error;
    }
    if (mine !== generation || keep()) return;
    const { note, body, version, body_html: bodyHtml, tasks: noteTasks } = read;
    const again = current?.id === id;
    const initial = formFields(note, body);
    draft = false;
    setCurrent({ id, version, archived: note.archived, initial, tasks: noteTasks });
    const number = document.createElement("span");
    number.className = "detail-id";
    number.textContent = `メモ ${note.id}`;
    field("note-title").replaceChildren(...(note.archived ? [archivedMark(), " "] : []), note.title, " ", number);
    showFields(note, noteTasks);
    if (body === "") {
      const none = document.createElement("p");
      none.className = "muted";
      none.textContent = "本文はありません";
      field("note-body").replaceChildren(none);
    } else {
      field("note-body").innerHTML = bodyHtml;
      addTableButtons(field("note-body"));
    }
    field("note-archive").textContent = note.archived ? "アーカイブを戻す" : "アーカイブ";
    fillForm(initial, noteTasks);
    setMode("view");
    fold.show();
    if (!again) fold.toTop();
  }

  // Shows, in place of what the panel showed, an empty draft of a new note with the focus at the end of the title:
  // the time it is opened and `_`, muted (data-prefilled) until something is typed in it.
  function openNew() {
    generation++;
    draft = true;
    draftTime = localTime();
    setCurrent(null);
    field("note-title").textContent = DRAFT_NAME;
    fillForm(emptyDraft(draftTime), []);
    const title = field("note-edit-title");
    title.dataset.prefilled = "";
    setMode("draft");
    fold.show();
    fold.toTop();
    title.focus();
    title.setSelectionRange(title.value.length, title.value.length);
  }

  // Shows the fields of the note in the reading mode: its tasks ([{id, title, status}]) each a button that opens it
  // (one without a file as text), its links to open.
  function showFields(note, noteTasks) {
    field("note-date").textContent = note.date;
    field("note-people").textContent = note.people.length === 0 ? "なし" : note.people.join(", ");
    field("note-bucket-value").textContent = note.bucket ?? NO_BUCKET;
    field("note-labels").replaceChildren(note.labels.length === 0 ? "なし" : labelChips(note.labels));
    field("note-tasks").replaceChildren(...(noteTasks.length === 0 ? [noneItem()] : noteTasks.map(taskItem)));
    showLinks(field("note-links"), note.links, (index, action) =>
      run(() => openNoteLink(current.id, current.version, index, action), reloadUnlessUnsaved),
    );
  }

  // Returns the item of a task of the note: `<ID> <status> <title>`, a button that opens it, or `<ID>（ありません）`.
  function taskItem(task) {
    const li = document.createElement("li");
    if (task.title === null) {
      li.className = "muted";
      li.textContent = `${task.id}（ありません）`;
      return li;
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "link-button note-task";
    button.dataset.id = String(task.id);
    button.textContent = `${task.id} ${statusText(task.status)} ${task.title}`;
    button.addEventListener("click", () => onOpenTask(task.id));
    li.append(button);
    return li;
  }

  // Puts `values` (the note as opened, or the draft) in the edit form; `noteTasks` are its tasks with their titles.
  function fillForm(values, noteTasks) {
    field("note-edit-title").value = values.title;
    field("note-edit-date").value = values.date;
    bucketField.reset(values.bucket);
    people.reset(values.people);
    labels.reset(values.labels);
    tasks.reset(noteTasks, null);
    links.reset(values.links);
    bodyMenu.reset();
    bodyEditor.setValue(values.body);
    images.reset();
  }

  // Shows the note to read ("view"), its edit form ("edit"), or the draft of a new note ("draft": the edit form, sent
  // by 作成). The form reads the people it offers each time it is shown.
  function setMode(mode) {
    if (mode !== "draft") delete field("note-edit-title").dataset.prefilled;
    if (mode !== "view") peopleOptions.load();
    field("note-view").hidden = mode !== "view";
    field("note-edit").hidden = mode !== "view";
    field("note-form").hidden = mode === "view";
    drawSave();
  }

  // Draws 保存 (作成 of a draft): enabled while the edit form has unsaved changes (a draft always has), disabled
  // otherwise. Left as it is while 保存 runs (busy draws it).
  function drawSave() {
    if (busy.running()) return;
    const dirty = draft || (current !== null && Object.keys(editedFields()).length > 0);
    field("note-save").textContent = draft ? "作成" : "保存";
    field("note-save").disabled = !dirty;
  }

  // Returns the values of the edit form.
  function formValues() {
    return {
      title: field("note-edit-title").value,
      date: field("note-edit-date").value,
      people: people.selected(),
      bucket: bucketField.selected(),
      labels: labels.selected(),
      tasks: tasks.selected().map((task) => task.id),
      links: links.values(),
      body: bodyEditor.value,
    };
  }

  // Returns the fields of the edit form changed from when the note was opened.
  function editedFields() {
    return changedFields(current.initial, formValues());
  }

  // Returns the names of what is typed and not saved: the draft as a whole, or the changed fields of the edit form.
  function unsavedFields() {
    if (draft) return [DRAFT_NAME];
    if (current === null) return [];
    const edited = editedFields();
    return Object.keys(FIELD_NAMES)
      .filter((name) => name in edited)
      .map((name) => FIELD_NAMES[name]);
  }

  // Returns a Promise of whether to go on with something that discards the unsaved fields but those `kept`: true when
  // there are none, else the answer of the dialog (see confirmDiscard for `options`).
  async function mayDiscard(kept = [], options = {}) {
    const lost = unsavedFields().filter((name) => !kept.includes(name));
    return lost.length === 0 || confirmDiscard(lost, options);
  }

  // Runs a write of the panel that sends the unsaved fields `sent`, after asking when the others would be lost by the
  // reading after it; then reads the panel by `reloadDetail`: by default again whatever was typed. Another note opened
  // while it runs (or a draft, or the panel closed) is read instead as after a write from outside the panel, keeping
  // what was typed there. One from 保存 shows it in progress once asked, as `shown` says (see busy.run); the others
  // (`shown` null) do not.
  async function write(action, sent, reloadDetail = reload, shown = null) {
    writes++;
    const started = current?.id ?? null;
    const readDetail = () => ((current?.id ?? null) === started ? reloadDetail() : reloadUnlessUnsaved());
    try {
      if (!(await mayDiscard(sent))) return;
      if (shown === null) await run(action, readDetail);
      else await busy.run(() => run(action, readDetail), shown);
    } finally {
      writes--;
    }
  }

  // Reads the open note again (discarding what was typed); does nothing when closed or showing a draft.
  function reload() {
    return current === null ? Promise.resolve() : open(current.id);
  }

  // Reads the open note again after a write from outside the panel, unless something typed is unsaved (before the
  // read or once it is answered).
  function reloadUnlessUnsaved() {
    const unsaved = () => unsavedFields().length > 0;
    return current === null || unsaved() ? Promise.resolve() : open(current.id, unsaved);
  }

  // Hides the panel, discarding a draft; a folded panel is closed too. A write shown in progress goes on without it.
  function close() {
    busy.release();
    generation++;
    draft = false;
    setCurrent(null);
    fold.close();
    bodyMenu.reset();
    delete field("note-edit-title").dataset.prefilled;
  }

  // Returns `fields` with the images their body refers to, if any.
  function withImages(fields) {
    const sent = "body" in fields ? images.sent(fields.body) : [];
    return sent.length === 0 ? fields : { ...fields, images: sent };
  }

  // Sends the fields changed from when the note was opened (保存 is disabled while none are).
  function save() {
    return editNote(current.id, { version: current.version, ...withImages(editedFields()) });
  }

  // Creates the note of the draft from all the fields of the form (a bucket is picked: see the form's submit), and
  // shows it to read unless another note or the draft was opened, or the panel closed, while it was being created.
  // The title: the time the draft was opened when nothing is typed after its `_`, none when emptied (the server puts
  // the time it is created), else as typed.
  async function create() {
    const mine = generation;
    const { title, ...values } = formValues();
    const sent = title === `${draftTime}_` ? draftTime : title;
    const { note } = await addNote({ ...withImages(values), ...(sent.trim() === "" ? {} : { title: sent }) });
    if (mine === generation) await open(note.id);
  }

  // Opens note `id` in place of what the panel shows, after asking when something typed would be lost; a folded panel
  // is shown again once asked, and a write shown in progress goes on without it (as the task's).
  async function openAfterAsking(id) {
    if (!(await mayDiscard())) return;
    busy.release();
    fold.unfold();
    await open(id);
  }

  // Opens an empty draft in place of what the panel shows, after asking as openAfterAsking does.
  async function openNewAfterAsking() {
    if (!(await mayDiscard())) return;
    busy.release();
    fold.unfold();
    openNew();
  }

  // Closes the panel after asking when something typed would be lost; returns a Promise of whether it was closed.
  async function closeAfterAsking() {
    if (!(await mayDiscard())) return false;
    close();
    return true;
  }

  // Deletes the note shown after asking; closes the panel once deleted.
  async function remove() {
    const { id, version, initial } = current;
    const agreed = await confirmAction({
      title: `メモ「${initial.title}」を削除しますか`,
      message: "本文の画像のファイルは残ります。data/ の git から戻せます",
      back: "やめる",
      proceed: "削除する",
    });
    if (!agreed) return;
    await run(
      async () => {
        await deleteNote(id, version);
        if (current?.id === id) close();
      },
      () => Promise.resolve(),
    );
  }

  for (const type of ["input", "change"]) field("note-form").addEventListener(type, drawSave);
  // What is typed in the draft's title is no longer muted, even if it is put back as it was.
  field("note-edit-title").addEventListener("input", () => delete field("note-edit-title").dataset.prefilled);
  // Sent by 保存 or by Enter in a field (no submitter), which counts as 保存; not without a bucket (checked before it is
  // shown in progress).
  field("note-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (bucketField.missing()) return;
    const button = field("note-save");
    if (draft) write(create, [DRAFT_NAME], reloadUnlessUnsaved, { button, text: "作成中…", done: "作成しました" });
    else write(save, Object.values(FIELD_NAMES), reload, { button, text: "保存中…", done: "保存しました" });
  });
  field("note-collapse").addEventListener("click", fold.collapse);
  field("note-close").addEventListener("click", closeAfterAsking);
  field("note-edit").addEventListener("click", () => setMode("edit"));
  // 本文を編集 on the body's frame edits the note as 編集 does, with the focus at the start of the body.
  field("note-body-edit").addEventListener("click", () => {
    setMode("edit");
    focusBodyAtStart();
  });
  field("note-archive").addEventListener("click", () =>
    write(() => editNote(current.id, { version: current.version, archived: !current.archived }), []),
  );
  field("note-delete").addEventListener("click", () => remove().catch((error) => showError(error.message)));
  field("note-make-task").addEventListener("click", () => {
    const { id, initial } = current;
    onMakeTask({ id, bucket: initial.bucket, labels: initial.labels });
  });
  field("note-body").addEventListener("click", (event) => {
    const box = event.target.closest("input.task-list-item-checkbox[data-line]");
    if (box === null) return;
    event.preventDefault();
    if (writes > 0) return;
    const body = toggleTaskBox(current.initial.body, Number(box.dataset.line));
    if (body !== null) write(() => editNote(current.id, { version: current.version, body }), []);
  });
  showImagesOnClick(field("note-body"));
  selectAllWithin(field("note-body"));
  wireBodyTables({
    editor: bodyEditor,
    button: tableButton,
    shown: field("note-body"),
    shownTask: () =>
      writes > 0 || current === null ? null : { id: current.id, version: current.version, body: current.initial.body },
    saveBody: (note, body) => write(() => editNote(note.id, { version: note.version, body }), []),
    showError,
  });
  // Sends nothing: discards a draft (closing the panel), or puts back the values of the note as opened and shows it to
  // read; asks first when that discards unsaved changes.
  field("note-cancel").addEventListener("click", async () => {
    if (!(await mayDiscard([], { cancel: true }))) return;
    if (draft) {
      close();
      return;
    }
    fillForm(current.initial, current.tasks);
    setMode("view");
  });

  confirmBeforeUnload(() => unsavedFields().length > 0);

  return {
    open: openAfterAsking,
    // Opens note `id` without asking (app.js has asked: see mayDiscard); a folded panel is shown again.
    show: (id) => {
      busy.release();
      fold.unfold();
      return open(id);
    },
    openNew: openNewAfterAsking,
    // Returns the ID of the note shown, or null for a draft or none.
    shown: () => current?.id ?? null,
    mayDiscard: () => mayDiscard(),
    closeAfterAsking,
    expand: fold.expand,
    reloadUnlessUnsaved,
  };
}

// Returns the item of an empty list of tasks.
function noneItem() {
  const li = document.createElement("li");
  li.textContent = "なし";
  return li;
}

// Wires the people field: the name typed in `input` is added as a chip of `chips` by Enter or `addButton` (trimmed; a
// blank one, one with "," or a line break, and one already there are not), and each chip's × takes it out. Returns
// {reset(names), selected()}; `onChange()` is called after each change of the people.
function createPeopleField(input, addButton, chips, onChange) {
  let picked = [];

  function draw() {
    const span = document.createElement("span");
    span.className = "people";
    for (const name of picked) {
      const chip = document.createElement("span");
      chip.className = "person";
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `${name} を外す`);
      remove.title = "外す";
      remove.addEventListener("click", () => set(picked.filter((p) => p !== name)));
      chip.append(name, remove);
      span.append(chip);
    }
    chips.replaceChildren(span);
  }

  function set(names) {
    picked = names;
    draw();
    onChange();
  }

  function add() {
    const name = input.value.trim();
    if (name === "" || /[,\r\n]/.test(name) || picked.includes(name)) return;
    input.value = "";
    set([...picked, name]);
  }

  addButton.addEventListener("click", add);
  // Enter adds the name instead of submitting the form.
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    add();
  });

  return {
    reset(names) {
      input.value = "";
      picked = [...names];
      draw();
    },
    selected: () => picked,
  };
}

// Wires the people offered to the people field (`datalist`) and returns {load()}, which reads the assignees of the
// queue (GET /api/queue) and the people of every note (GET /api/notes?state=all) and lists them in the order of
// sort() (my own tasks' assignee as the queue has it, "me"). Only the latest read is drawn; one that fails shows its
// error.
function createPeopleOptions(datalist, showError) {
  let reads = 0;
  return {
    load() {
      const mine = ++reads;
      Promise.all([getQueue(), getNotes({ ...NO_NOTE_FILTER, state: "all" })]).then(
        ([queue, notes]) => {
          if (mine !== reads) return;
          const names = new Set([
            ...queue.tasks.map((task) => task.assignee),
            ...notes.notes.flatMap((note) => note.people),
          ]);
          datalist.replaceChildren(
            ...[...names].sort().map((name) => {
              const option = document.createElement("option");
              option.value = name;
              return option;
            }),
          );
        },
        (error) => {
          if (mine === reads) showError(error.message);
        },
      );
    },
  };
}
