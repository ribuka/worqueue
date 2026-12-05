// The settings view: the table of every label (its chip, how many tasks and notes have it, and how many links) and the
// editor of one label, open as the hash's `edit` names it: its name, its color, its links, and 削除, each written at
// once; and the table of every bucket (its name, how many tasks and notes have it, how many links, and the field that
// renames it) and the editor of one bucket's links, open as the hash's `bucket` names it. One editor (of a label or a
// bucket) is open at a time.

import {
  deleteLabel,
  editBucket,
  editLabel,
  getBuckets,
  getLabels,
  openBucketLink,
  openLabelLink,
  renameBucket,
  renameLabel,
} from "./api.js";
import { confirmAction } from "./confirm.js";
import { notesOfHash, settingsHash } from "./filter.js";
import { labelChip, withLabelColors } from "./labels.js";
import { showLinks } from "./links.js";

// Wires the settings inside `root` and returns {show(editor), reload()}: show reads GET /api/labels and GET
// /api/buckets and draws the tables, with `editor` ({kind, name} as parseHash gives it) open (none for null or a name
// it does not have); reload reads them again keeping the editor. `run(action)` runs a write and refreshes the page
// (reload included); `showError(message)` shows an error.
export function createSettings(root, { run, showError }) {
  const rows = root.querySelector("#label-table tbody");
  const empty = root.querySelector("#label-table-empty");
  const buckets = createBucketTable(root, { run, showError });
  let labels = [];
  let version = "none";
  let editing = null;
  // Counts the reads: only the latest one is drawn.
  let reads = 0;

  async function show(editor) {
    editing = editor;
    const mine = ++reads;
    const [answer, bucketAnswer] = await Promise.all([withLabelColors(getLabels()), getBuckets()]);
    if (mine !== reads) return;
    ({ labels, version } = answer);
    draw();
    buckets.render(bucketAnswer, editing?.kind === "bucket" ? editing.name : null);
  }

  function draw() {
    empty.hidden = labels.length > 0;
    const label = editing?.kind === "label" ? labels.find((l) => l.name === editing.name) : undefined;
    rows.replaceChildren(
      ...labels.flatMap((l) => (l === label ? [labelRow(l, true), editorRow(l)] : [labelRow(l, false)])),
    );
    // The color input of a label without a color starts at that of its chip, known once the chip is on the page.
    const editor = rows.querySelector(".label-editor-row");
    if (editor !== null && label.color === null) {
      const chip = editor.previousElementSibling.querySelector(".label");
      editor.querySelector(".label-color").value = hexOf(getComputedStyle(chip).backgroundColor);
    }
  }

  // Returns the row of a label: its chip, its count, its number of links, and 編集 (閉じる when its editor is open),
  // which opens its editor (closing any other) or closes it through the hash.
  function labelRow(label, open) {
    const row = document.createElement("tr");
    row.dataset.name = label.name;
    const counts = countsCell(label.count, label.note_count, notesOfHash("label", label.name));
    const toggle = editButton({ kind: "label", name: label.name }, open);
    row.append(cell(labelChip(label.name)), counts, cell(`リンク ${label.links.length}`), cell(toggle));
    return row;
  }

  // Returns the row of the editor of a label: its name, its color, its links, and 削除.
  function editorRow(label) {
    const editor = document.createElement("div");
    editor.className = "label-editor";
    editor.append(
      heading("名前"),
      nameFields(label),
      heading("色"),
      colorFields(label),
      heading("リンク"),
      ...linkFields("label", label.links, (index, action) => openLink(label.name, index, action), (links) =>
        run(() => editLabel(label.name, version, { links })),
      ),
      button("btn label-delete danger", "削除", () => remove(label)),
    );
    return editorRowOf("label", editor, 4);
  }

  // Returns the fields of a label's name: its input and 名前を変える, which can be pressed while the name typed
  // (stripped) is not empty and not the current one.
  function nameFields(label) {
    const name = input("label-name", "名前");
    name.value = label.name;
    const rename = button("btn label-rename", "名前を変える", () => renameTo(label, name.value.trim()));
    const update = () => {
      const typed = name.value.trim();
      rename.disabled = typed === "" || typed === label.name;
    };
    name.addEventListener("input", update);
    update();
    return fields("label-name-field", name, rename);
  }

  // Renames a label to `typed`: at once for a new name, after asking for a name that is already a label (merging the
  // two). On success, the hash opens the editor of the new name.
  async function renameTo(label, typed) {
    const merge = labels.some((l) => l.name === typed);
    if (merge) {
      const agreed = await confirmAction({
        title: `「${typed}」はもうあります`,
        message: `「${label.name}」を付けた ${label.count} 件のタスクと ${label.note_count} 件のメモを「${typed}」にまとめ、リンクも合わせます`,
        back: "やめる",
        proceed: "まとめる",
      });
      if (!agreed) return;
    }
    await run(async () => {
      await renameLabel(label.name, version, typed, merge);
      location.hash = settingsHash({ kind: "label", name: typed });
    });
  }

  // Returns the fields of a label's color: the color input (written once chosen, on change) and 自動に戻す, which takes
  // the color out (it can be pressed only while the label has one).
  function colorFields(label) {
    const color = input("label-color", "色");
    color.type = "color";
    if (label.color !== null) color.value = label.color;
    color.addEventListener("change", () => run(() => editLabel(label.name, version, { color: color.value })));
    const auto = button("btn label-color-auto", "自動に戻す", () => run(() => editLabel(label.name, version, { color: null })));
    auto.disabled = label.color === null;
    return fields("label-color-field", color, auto);
  }

  // Deletes a label after asking, naming how many tasks have it. On success, the hash closes the editor.
  async function remove(label) {
    const agreed = await confirmAction({
      title: `ラベル「${label.name}」を削除します`,
      message:
        label.count + label.note_count === 0
          ? `ラベル「${label.name}」のリンクと色を消します`
          : `ラベル「${label.name}」を ${label.count} 件のタスクと ${label.note_count} 件のメモから外し、リンクと色も消します`,
      back: "やめる",
      proceed: "削除する",
    });
    if (!agreed) return;
    await run(async () => {
      await deleteLabel(label.name, version);
      location.hash = settingsHash(null);
    });
  }

  // Opens a label's local link; nothing is written, so the page is not read again.
  function openLink(name, index, action) {
    showOpened(openLabelLink(name, version, index, action), showError);
  }

  return { show, reload: () => show(editing) };
}

// Wires the table of the buckets inside `root` and returns {render({buckets, version}, editing)}, which draws one row per
// bucket of `buckets` (from GET /api/buckets, read at `version` of buckets.yml): its name, how many tasks and notes
// have it, how many links, the field of its new name, 名前を変える, and 編集; with the editor of the bucket `editing`
// open under its row (none for null or a name it does not have). `run(action)` runs a write and refreshes the page;
// `showError(message)` shows an error.
function createBucketTable(root, { run, showError }) {
  const rows = root.querySelector("#bucket-table tbody");
  const empty = root.querySelector("#bucket-table-empty");
  let buckets = [];
  let version = "none";
  let editing = null;

  function render(answer, next) {
    ({ buckets, version } = answer);
    editing = next;
    empty.hidden = buckets.length > 0;
    rows.replaceChildren(
      ...buckets.flatMap((b) => (b.name === editing ? [bucketRow(b, true), editorRow(b)] : [bucketRow(b, false)])),
    );
  }

  // Returns the row of a bucket, whose 名前を変える can be pressed while the name typed (stripped) is not empty and
  // not the current one, and whose 編集 (閉じる when its editor is open) opens its editor (closing any other) or closes
  // it through the hash.
  function bucketRow(bucket, open) {
    const row = document.createElement("tr");
    row.dataset.name = bucket.name;
    const name = input("bucket-name", "名前");
    name.value = bucket.name;
    const rename = button("btn bucket-rename", "名前を変える", () => renameTo(bucket, name.value.trim()));
    const update = () => {
      const typed = name.value.trim();
      rename.disabled = typed === "" || typed === bucket.name;
    };
    name.addEventListener("input", update);
    update();
    const counts = countsCell(bucket.count, bucket.note_count, notesOfHash("bucket", bucket.name));
    const toggle = editButton({ kind: "bucket", name: bucket.name }, open);
    row.append(cell(bucket.name), counts, cell(`リンク ${bucket.links.length}`), cell(name), cell(rename), cell(toggle));
    return row;
  }

  // Returns the row of the editor of a bucket: its links.
  function editorRow(bucket) {
    const editor = document.createElement("div");
    editor.className = "bucket-editor";
    const open = (index, action) => showOpened(openBucketLink(bucket.name, version, index, action), showError);
    const save = (links) => run(() => editBucket(bucket.name, version, links));
    editor.append(heading("リンク"), ...linkFields("bucket", bucket.links, open, save));
    return editorRowOf("bucket", editor, 6);
  }

  // Renames a bucket to `typed`: at once for a new name, after asking for a name that is already a bucket (merging
  // the two, their links too). An error leaves the name typed. On success, the hash opens the editor of the new name
  // when that of the bucket is open.
  async function renameTo(bucket, typed) {
    const merge = buckets.some((b) => b.name === typed);
    if (merge) {
      const agreed = await confirmAction({
        title: `「${typed}」はもうあります`,
        message: `「${bucket.name}」の ${bucket.count} 件のタスクと ${bucket.note_count} 件のメモを「${typed}」にまとめ、リンクも合わせます`,
        back: "やめる",
        proceed: "まとめる",
      });
      if (!agreed) return;
    }
    const open = bucket.name === editing;
    await run(async () => {
      await renameBucket(bucket.name, typed, merge);
      if (open) location.hash = settingsHash({ kind: "bucket", name: typed });
    });
  }

  return { render };
}

// Returns 編集 of the row of `editor` ({kind, name}), 閉じる when it is `open`, which opens it (closing any other) or
// closes it through the hash.
function editButton(editor, open) {
  const toggle = button(`btn ${editor.kind}-edit`, open ? "閉じる" : "編集", () => {
    location.hash = settingsHash(open ? null : editor);
  });
  toggle.setAttribute("aria-expanded", String(open));
  return toggle;
}

// Returns the row (`<tr class="<kind>-editor-row">`) that holds `editor` across the `columns` of its table.
function editorRowOf(kind, editor, columns) {
  const row = document.createElement("tr");
  row.className = `${kind}-editor-row`;
  const td = cell(editor);
  td.colSpan = columns;
  row.append(td);
  return row;
}

// Shows the end of the opening of a local link (`opening`, a Promise of the API): the error hidden, or shown. Nothing
// is written, so the page is not read again.
function showOpened(opening, showError) {
  opening.then(
    () => showError(null),
    (error) => showError(error.message),
  );
}

// Returns the list of the links `links` of a label or a bucket, each to open (by `onOpen(index, action)`) and 外す, and
// the fields that add one (of the classes `<kind>-link-*`); `save(links)` writes the whole links after 外す or 追加.
function linkFields(kind, links, onOpen, save) {
  const list = document.createElement("ul");
  list.className = "links";
  showLinks(list, links, onOpen, (index) => save(links.filter((_, i) => i !== index)));
  return [list, addFields(kind, (link) => save(withLink(links, link)))];
}

// Returns `links` with `link` added at the end, or, when its location is already there, in place of that link (its
// name replaced), as `wq label edit --add-link` does.
function withLink(links, link) {
  return links.some((l) => l.url === link.url)
    ? links.map((l) => (l.url === link.url ? link : l))
    : [...links, link];
}

// Returns the fields that add a link (of the classes `<kind>-link-*`): its location, its name, and 追加 (or Enter in
// either field), which calls `onAdd({url, title})` with the values stripped (an empty name as null; the server checks
// the location).
function addFields(kind, onAdd) {
  const url = input(`${kind}-link-url`, "場所（URL か絶対パス）");
  const title = input(`${kind}-link-title`, "表示名（任意）");
  const submit = () => onAdd({ url: url.value.trim(), title: title.value.trim() || null });
  const add = button(`btn ${kind}-link-submit`, "追加", submit);
  for (const field of [url, title]) {
    field.addEventListener("keydown", (event) => {
      if (event.key === "Enter") submit();
    });
  }
  return fields(`${kind}-link-add`, url, title, add);
}

// Returns "#rrggbb" for a computed color "rgb(r, g, b)".
function hexOf(rgb) {
  const [r, g, b] = rgb.match(/\d+/g).map(Number);
  return `#${[r, g, b].map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

// Returns a div of `className` holding `children` in a row.
function fields(className, ...children) {
  const div = document.createElement("div");
  div.className = className;
  div.append(...children);
  return div;
}

// Returns a heading of the editor.
function heading(text) {
  const h3 = document.createElement("h3");
  h3.textContent = text;
  return h3;
}

// Returns a button (type="button") of `className` with `text` that runs `onClick`.
function button(className, text, onClick) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = text;
  element.addEventListener("click", onClick);
  return element;
}

// Returns a text input of `className` with `placeholder` (also its accessible name).
function input(className, placeholder) {
  const element = document.createElement("input");
  element.className = className;
  element.placeholder = placeholder;
  element.setAttribute("aria-label", placeholder);
  return element;
}

// Returns the cell of the counts of a label or a bucket: `タスク <n> 件・メモ <m> 件`, `メモ <m> 件` a link to
// `notesHash` (the notes with it) when `m` is 1 or more.
function countsCell(count, noteCount, notesHash) {
  const notes = document.createElement(noteCount > 0 ? "a" : "span");
  notes.className = "note-count";
  notes.textContent = `メモ ${noteCount} 件`;
  if (noteCount > 0) notes.href = notesHash;
  const td = cell(`タスク ${count} 件・`);
  td.append(notes);
  return td;
}

// Returns a table cell holding `content` (a node or text).
function cell(content) {
  const td = document.createElement("td");
  td.append(content);
  return td;
}
