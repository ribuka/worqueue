// Opens the table dialog on the body of the detail panel: from the table button of the body field (a new table at the
// cursor, or the table the cursor is in), and from the edit button of a table shown to read.

import { getTableRanges } from "./api.js";
import {
  applyChange,
  emptyTable,
  insertion,
  lineAt,
  parseTable,
  replacement,
  sameTable,
  serializeTable,
} from "./table.js";
import { lineIcon } from "./svg.js";
import { openTableDialog } from "./tabledialog.js";

// The error of the table button in a table of a list or a quote, which the dialog does not edit.
const NESTED_TABLE = "箇条書き・引用の中の表はダイアログで編集できません";
// The pencil of 編集 of the panel's head (index.html).
const PENCIL = ["M11 2.5 13.5 5 5.5 13H3v-2.5z", "M9.5 4 12 6.5"];

// Returns the edit button of a table shown: the pencil, with its name to read and its title.
function editButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "icon-button table-edit";
  button.setAttribute("aria-label", "表を編集");
  button.title = "表を編集";
  button.append(lineIcon(PENCIL));
  return button;
}

// Puts each top-level table of the body shown in `container` (one with its lines, `data-line-start`) in a
// `.table-wrap` with its edit button, shown on hover.
export function addTableButtons(container) {
  for (const table of container.querySelectorAll("table[data-line-start]")) {
    const wrap = document.createElement("div");
    wrap.className = "table-wrap";
    table.replaceWith(wrap);
    wrap.append(table, editButton());
  }
}

// Wires the table button `button` of the body field `field`, and the edit buttons of the tables shown in `shown`.
// `shownTask()` returns the task shown to read ({id, version, body}), or null when a table must not be written (a
// write of the panel runs); `saveBody(task, body)` sends the body of that task; `showError(message)` shows an error.
export function wireBodyTables({ field, button, shown, shownTask, saveBody, showError }) {
  button.addEventListener("click", () => editTableInField(field, showError));
  shown.addEventListener("click", (event) => {
    const edit = event.target.closest("button.table-edit");
    if (edit === null) return;
    const task = shownTask();
    if (task !== null) editTableShown(edit.parentElement.querySelector("table"), task, saveBody);
  });
}

// Opens the dialog on the table the cursor of the body field is in, or on a new table; on OK puts it in the field
// (unsaved: an `input` event draws the changes). Does nothing if the field changed meanwhile.
async function editTableInField(field, showError) {
  const text = field.value;
  const line = lineAt(text, field.selectionStart);
  let tables;
  try {
    ({ tables } = await getTableRanges(text));
  } catch (error) {
    showError(error.message);
    return;
  }
  if (field.value !== text) return;
  const found = tables.find((table) => table.start <= line && line < table.end);
  if (found?.nested) {
    showError(NESTED_TABLE);
    return;
  }
  const opened = found ? parseTable(text.split("\n").slice(found.start, found.end)) : emptyTable();
  const edited = await openTableDialog(opened);
  if (edited === null || field.value !== text || (found && sameTable(opened, edited))) return;
  const lines = serializeTable(edited);
  const change = found ? replacement(text, found.start, found.end, lines) : insertion(text, line, lines);
  field.setRangeText(change.insert, change.from, change.to, "end");
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

// Opens the dialog on `table` (shown to read, with its lines) of `task`, and on OK with changes saves the body with
// those lines replaced.
async function editTableShown(table, task, saveBody) {
  const start = Number(table.dataset.lineStart);
  const end = Number(table.dataset.lineEnd);
  const opened = parseTable(task.body.split("\n").slice(start, end));
  const edited = await openTableDialog(opened);
  if (edited === null || sameTable(opened, edited)) return;
  saveBody(task, applyChange(task.body, replacement(task.body, start, end, serializeTable(edited))));
}
