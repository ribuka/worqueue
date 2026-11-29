// The settings view: the table of every label (its chip, how many tasks have it, and how many links) and the editor
// of one label's links, open as the hash's `edit` names it, which writes each change to labels.yml at once.

import { editLabelLinks, getLabels, openLabelLink } from "./api.js";
import { settingsHash } from "./filter.js";
import { labelChip } from "./labels.js";
import { showLinks } from "./links.js";

// Wires the settings inside `root` and returns {show(edit), reload()}: show reads GET /api/labels and draws the
// table with the editor of the label `edit` open (none for null or a name it does not have); reload reads them
// again keeping the editor. `run(action)` runs a write and refreshes the page (reload included); `showError(message)`
// shows an error.
export function createSettings(root, { run, showError }) {
  const rows = root.querySelector("#label-table tbody");
  const empty = root.querySelector("#label-table-empty");
  let labels = [];
  let version = "none";
  let editing = null;
  // Counts the reads: only the latest one is drawn.
  let reads = 0;

  async function show(edit) {
    editing = edit;
    const mine = ++reads;
    const answer = await getLabels();
    if (mine !== reads) return;
    ({ labels, version } = answer);
    draw();
  }

  function draw() {
    empty.hidden = labels.length > 0;
    rows.replaceChildren(
      ...labels.flatMap((label) =>
        label.name === editing ? [labelRow(label, true), editorRow(label)] : [labelRow(label, false)],
      ),
    );
  }

  // Returns the row of a label: its chip, its count, its number of links, and 編集 (閉じる when its editor is open),
  // which opens its editor (closing any other) or closes it through the hash.
  function labelRow(label, open) {
    const row = document.createElement("tr");
    row.dataset.name = label.name;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "label-edit";
    toggle.textContent = open ? "閉じる" : "編集";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.addEventListener("click", () => {
      location.hash = settingsHash(open ? null : label.name);
    });
    row.append(cell(labelChip(label.name)), cell(`${label.count} 件`), cell(`リンク ${label.links.length}`), cell(toggle));
    return row;
  }

  // Returns the row of the editor of a label's links: each to open and 外す, and the fields that add one.
  function editorRow(label) {
    const editor = document.createElement("div");
    editor.className = "label-editor";
    const heading = document.createElement("h3");
    heading.textContent = "リンク";
    const list = document.createElement("ul");
    list.className = "links";
    const save = (links) => run(() => editLabelLinks(label.name, version, links));
    showLinks(
      list,
      label.links,
      (index, action) => openLink(label.name, index, action),
      (index) => save(label.links.filter((_, i) => i !== index)),
    );
    editor.append(heading, list, addFields((link) => save(withLink(label.links, link))));
    const row = document.createElement("tr");
    row.className = "label-editor-row";
    const td = cell(editor);
    td.colSpan = 4;
    row.append(td);
    return row;
  }

  // Opens a label's local link; nothing is written, so the page is not read again.
  function openLink(name, index, action) {
    openLabelLink(name, version, index, action).then(
      () => showError(null),
      (error) => showError(error.message),
    );
  }

  return { show, reload: () => show(editing) };
}

// Returns `links` with `link` added at the end, or, when its location is already there, in place of that link (its
// name replaced), as `wq label edit --add-link` does.
function withLink(links, link) {
  return links.some((l) => l.url === link.url)
    ? links.map((l) => (l.url === link.url ? link : l))
    : [...links, link];
}

// Returns the fields that add a link: its location, its name, and 追加 (or Enter in either field), which calls
// `onAdd({url, title})` with the values stripped (an empty name as null; the server checks the location).
function addFields(onAdd) {
  const fields = document.createElement("div");
  fields.className = "label-link-add";
  const url = input("label-link-url", "場所（URL か絶対パス）");
  const title = input("label-link-title", "表示名（任意）");
  const add = document.createElement("button");
  add.type = "button";
  add.className = "label-link-submit";
  add.textContent = "追加";
  const submit = () => onAdd({ url: url.value.trim(), title: title.value.trim() || null });
  add.addEventListener("click", submit);
  for (const field of [url, title]) {
    field.addEventListener("keydown", (event) => {
      if (event.key === "Enter") submit();
    });
  }
  fields.append(url, title, add);
  return fields;
}

// Returns a text input of `className` with `placeholder` (also its accessible name).
function input(className, placeholder) {
  const element = document.createElement("input");
  element.className = className;
  element.placeholder = placeholder;
  element.setAttribute("aria-label", placeholder);
  return element;
}

// Returns a table cell holding `content` (a node or text).
function cell(content) {
  const td = document.createElement("td");
  td.append(content);
  return td;
}
