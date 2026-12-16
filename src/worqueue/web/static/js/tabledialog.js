// The dialog that edits a table of the body as a grid of cells: `＋` at its right and bottom edges adds a column or a
// row, the handle (⋮⋮) of a row or a column moves it by a drag and opens its menu (add, remove, align), and Tab moves
// between the cells. Its format bar (formatbar.js) formats the selection of the cell focused last. It asks before
// discarding changes (also when the page is left), and a click outside it does nothing.

import { createCellFormatBar } from "./formatbar.js";
import {
  addColumn,
  addRow,
  alignColumn,
  moveColumn,
  moveRow,
  removeColumn,
  removeRow,
  sameTable,
  setCell,
} from "./table.js";
import { confirmBeforeUnload, confirmDiscard } from "./unsaved.js";

const dialog = document.getElementById("table-dialog");
const grid = document.getElementById("table-grid");
const formatBar = document.getElementById("table-format-bar");

// The types of the data of a drag of a handle: only the dialog's rows and columns take them.
const ROW_TYPE = "application/x-worqueue-table-row";
const COLUMN_TYPE = "application/x-worqueue-table-column";
// The name of the dialog's changes in the confirmation of discarding them.
const TABLE_NAME = "表";
// The alignments a column's menu sets, with their names.
const ALIGNMENTS = [
  [null, "揃えなし"],
  ["left", "左寄せ"],
  ["center", "中央寄せ"],
  ["right", "右寄せ"],
];

let initial = null; // the table as opened
let table = null; // the table as edited
let finish = null; // resolves the Promise of openTableDialog
let dragging = null; // the handle dragged: {kind: "row" or "column", index}
let menuHandle = null; // the handle whose menu is open
let focusedCell = null; // the cell's field focused last, which the format bar formats

// The format bar formats the cell focused last; when it has left the grid (its row or column removed, or the grid
// drawn again), the header's first cell.
const formatKey = createCellFormatBar(formatBar, () =>
  focusedCell !== null && grid.contains(focusedCell) ? focusedCell : cellAt(-1, 0),
);

// Shows the dialog with `opened` (a table of table.js) and returns a Promise of the table edited (OK) or null
// (closed without OK). While it is open, another call gets null at once.
export function openTableDialog(opened) {
  if (dialog.open) return Promise.resolve(null);
  initial = opened;
  table = opened;
  dialog.showModal();
  render({ row: -1, column: 0 });
  return new Promise((resolve) => {
    finish = resolve;
  });
}

// Closes the dialog with `result` (the table, or null).
function close(result) {
  closeMenu();
  dialog.close();
  grid.replaceChildren();
  finish(result);
}

// Closes the dialog without the changes: at once when there are none, else after asking (編集に戻る keeps it open).
async function cancel() {
  if (!sameTable(initial, table) && !(await confirmDiscard([TABLE_NAME], { cancel: true }))) return;
  close(null);
}

// Draws the grid of `table`, then puts the focus on the cell `focus` ({row, column}; row -1 for the header) if any.
function render(focus = null) {
  closeMenu();
  const editor = document.createElement("div");
  editor.className = "table-editor";
  const element = document.createElement("table");
  element.className = "table-edit-grid";
  element.append(columnHandles(), ...[-1, ...table.rows.keys()].map(rowElement));
  editor.append(element, addButton("table-add-column", "列を追加"), addButton("table-add-row", "行を追加"));
  grid.replaceChildren(editor);
  for (const cell of grid.querySelectorAll(".table-cell")) fitHeight(cell);
  if (focus !== null) cellAt(focus.row, focus.column)?.focus();
}

// Returns the cell's field at `row` (-1 for the header) and `column`, if any.
function cellAt(row, column) {
  return grid.querySelector(`tr[data-row="${row}"] .table-cell[data-column="${column}"]`);
}

// Returns a handle (⋮⋮) of a row or a column (`kind`) with its index and its name to read.
function handle(kind, index, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `table-handle ${kind}-handle`;
  button.draggable = true;
  button.textContent = "⋮⋮";
  button.dataset.index = String(index);
  button.setAttribute("aria-label", label);
  button.setAttribute("aria-haspopup", "menu");
  button.setAttribute("aria-expanded", "false");
  button.addEventListener("click", () => (menuHandle === button ? closeMenu() : openMenu(button, kind, index)));
  button.addEventListener("dragstart", (event) => {
    closeMenu();
    dragging = { kind, index };
    event.dataTransfer.setData(kind === "row" ? ROW_TYPE : COLUMN_TYPE, String(index));
    event.dataTransfer.effectAllowed = "move";
  });
  button.addEventListener("dragend", () => {
    dragging = null;
    clearDropMarks();
  });
  return button;
}

// Returns the row of the columns' handles, above the cells (its first cell is above the rows' handles).
function columnHandles() {
  const tr = document.createElement("tr");
  tr.className = "column-handles";
  const corner = document.createElement("td");
  tr.append(
    corner,
    ...table.header.map((_, column) => {
      const td = document.createElement("td");
      td.className = "column-handle-cell";
      td.dataset.column = String(column);
      td.append(handle("column", column, `列 ${column + 1} の操作`));
      return td;
    }),
  );
  return tr;
}

// Returns the row `row` of the grid (-1 for the header, which has no handle and takes no drop of a row).
function rowElement(row) {
  const tr = document.createElement("tr");
  tr.dataset.row = String(row);
  const cells = row < 0 ? table.header : table.rows[row];
  if (row < 0) tr.className = "header-row";
  const handleCell = document.createElement("td");
  handleCell.className = "row-handle-cell";
  if (row >= 0) handleCell.append(handle("row", row, `行 ${row + 1} の操作`));
  tr.append(handleCell, ...cells.map((text, column) => cellElement(row, column, text)));
  if (row >= 0) wireRowDrop(tr, row);
  return tr;
}

// Returns the cell at `row` and `column` with its field holding `text`.
function cellElement(row, column, text) {
  const td = document.createElement("td");
  td.className = "cell";
  td.dataset.column = String(column);
  const field = document.createElement("textarea");
  field.className = "table-cell";
  field.rows = 1;
  field.value = text;
  field.dataset.column = String(column);
  // The column's alignment shows in its cells as it will in the table.
  field.style.textAlign = table.align[column] ?? "";
  field.setAttribute("aria-label", row < 0 ? `見出し ${column + 1}` : `行 ${row + 1} 列 ${column + 1}`);
  field.addEventListener("input", () => {
    table = setCell(table, row, column, field.value);
    fitHeight(field);
  });
  field.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    event.preventDefault();
    moveFocus(field, event.shiftKey);
  });
  field.addEventListener("keydown", formatKey);
  td.append(field);
  wireColumnDrop(td, column);
  return td;
}

// Makes a cell's field as tall as its text.
function fitHeight(field) {
  field.style.height = "auto";
  field.style.height = `${field.scrollHeight}px`;
}

// Moves the focus from `field` to the next cell (the previous one when `back`), from the header's left, row by row.
// Tab in the last cell adds a row and goes to its first cell; Shift+Tab in the first cell does nothing.
function moveFocus(field, back) {
  const fields = [...grid.querySelectorAll(".table-cell")];
  const next = fields.indexOf(field) + (back ? -1 : 1);
  if (next < 0) return;
  if (next < fields.length) {
    fields[next].focus();
    return;
  }
  table = addRow(table, table.rows.length);
  render({ row: table.rows.length - 1, column: 0 });
}

// Returns the `＋` along an edge (`id`: table-add-column at the right, table-add-row at the bottom), which adds a
// column or a row at the end.
function addButton(id, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.id = id;
  button.className = "table-add";
  button.textContent = "＋";
  button.setAttribute("aria-label", label);
  button.title = label;
  button.addEventListener("click", () => {
    if (id === "table-add-column") {
      table = addColumn(table, table.header.length);
      render({ row: -1, column: table.header.length - 1 });
    } else {
      table = addRow(table, table.rows.length);
      render({ row: table.rows.length - 1, column: 0 });
    }
  });
  return button;
}

// Returns whether the pointer of `event` is in the first half of `element`: its upper half, or its left half when
// `horizontal`.
function inFirstHalf(element, event, horizontal) {
  const rect = element.getBoundingClientRect();
  return horizontal ? event.clientX < rect.left + rect.width / 2 : event.clientY < rect.top + rect.height / 2;
}

// Wires the drop of a drag of handles of `kind` on `element` (a row, or a cell of a column) at `index`: before it on
// its first half, after it on the other; `move(from, place)` makes the move.
function wireDrop(element, kind, index, move) {
  const type = kind === "row" ? ROW_TYPE : COLUMN_TYPE;
  const marked = () => (kind === "row" ? [element] : grid.querySelectorAll(`td.cell[data-column="${index}"]`));
  const takes = (event) => dragging?.kind === kind && event.dataTransfer.types.includes(type);
  element.addEventListener("dragover", (event) => {
    if (!takes(event)) return;
    event.preventDefault();
    const first = inFirstHalf(element, event, kind === "column");
    clearDropMarks();
    for (const mark of marked()) mark.classList.add(first ? "drop-before" : "drop-after");
  });
  element.addEventListener("drop", (event) => {
    if (!takes(event)) return;
    event.preventDefault();
    const place = inFirstHalf(element, event, kind === "column") ? index : index + 1;
    const from = dragging.index;
    clearDropMarks();
    dragging = null;
    move(from, place);
  });
}

function wireRowDrop(tr, row) {
  wireDrop(tr, "row", row, (from, place) => {
    table = moveRow(table, from, place);
    render();
  });
}

function wireColumnDrop(td, column) {
  wireDrop(td, "column", column, (from, place) => {
    table = moveColumn(table, from, place);
    render();
  });
}

function clearDropMarks() {
  for (const element of grid.querySelectorAll(".drop-before, .drop-after")) {
    element.classList.remove("drop-before", "drop-after");
  }
}

// Shows the handles of the row and the column under the pointer (the others stay hidden).
function showHandles(event) {
  const row = event.target.closest?.("tr[data-row]")?.dataset.row;
  const column = event.target.closest?.("[data-column]")?.dataset.column;
  for (const button of grid.querySelectorAll(".table-handle")) {
    const kind = button.classList.contains("row-handle") ? row : column;
    button.classList.toggle("hovered", kind !== undefined && button.dataset.index === kind);
  }
}

// Opens the menu of the handle `button` of a row or a column (`kind`) at `index`, below it.
function openMenu(button, kind, index) {
  closeMenu();
  const menu = document.createElement("div");
  menu.className = "menu-body table-menu";
  menu.setAttribute("role", "menu");
  menu.append(...(kind === "row" ? rowItems(index) : columnItems(index)));
  const editor = grid.querySelector(".table-editor");
  const box = editor.getBoundingClientRect();
  const at = button.getBoundingClientRect();
  menu.style.top = `${at.bottom - box.top + 4}px`;
  menu.style.left = `${at.left - box.left}px`;
  editor.append(menu);
  menuHandle = button;
  button.setAttribute("aria-expanded", "true");
}

function closeMenu() {
  grid.querySelector(".table-menu")?.remove();
  menuHandle?.setAttribute("aria-expanded", "false");
  menuHandle = null;
}

// Returns an item of a handle's menu: `label`, running `action()` (which changes the table and draws it again).
function menuItem(label, action, { disabled = false, pressed = null } = {}) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "menu-item";
  button.setAttribute("role", "menuitem");
  button.textContent = label;
  button.disabled = disabled;
  if (pressed !== null) button.setAttribute("aria-pressed", String(pressed));
  button.addEventListener("click", action);
  return button;
}

// The items of a row's menu: add above, add below, remove.
function rowItems(row) {
  return [
    menuItem("上に行を追加", () => {
      table = addRow(table, row);
      render({ row, column: 0 });
    }),
    menuItem("下に行を追加", () => {
      table = addRow(table, row + 1);
      render({ row: row + 1, column: 0 });
    }),
    menuItem("行を削除", () => {
      table = removeRow(table, row);
      render({ row: Math.min(row, table.rows.length - 1), column: 0 });
    }),
  ];
}

// The items of a column's menu: add on the left, add on the right, its alignments (the current one pressed), and
// remove (disabled for the only column).
function columnItems(column) {
  return [
    menuItem("左に列を追加", () => {
      table = addColumn(table, column);
      render({ row: -1, column });
    }),
    menuItem("右に列を追加", () => {
      table = addColumn(table, column + 1);
      render({ row: -1, column: column + 1 });
    }),
    ...ALIGNMENTS.map(([align, label]) =>
      menuItem(
        label,
        () => {
          table = alignColumn(table, column, align);
          render({ row: -1, column });
        },
        { pressed: table.align[column] === align },
      ),
    ),
    menuItem(
      "列を削除",
      () => {
        table = removeColumn(table, column);
        render({ row: -1, column: Math.min(column, table.header.length - 1) });
      },
      { disabled: table.header.length === 1 },
    ),
  ];
}

// The changes of the dialog are only here until OK: the body field and the panel do not hold them yet.
confirmBeforeUnload(() => dialog.open && !sameTable(initial, table));
document.getElementById("table-ok").addEventListener("click", () => close(table));
document.getElementById("table-cancel").addEventListener("click", cancel);
// Esc with a menu of the format bar open closes only that menu (menu.js closes it on the document): stopping the
// keydown's default stops the dialog's `cancel`.
dialog.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && formatBar.querySelector("details.menu[open]") !== null) event.preventDefault();
});
// Esc closes an open menu first, then asks as キャンセル does; the dialog never closes by itself.
dialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  if (menuHandle !== null) {
    const button = menuHandle;
    closeMenu();
    button.focus();
    return;
  }
  cancel();
});
// A click outside the open menu (but on its handle, which closes it itself) closes it.
dialog.addEventListener("click", (event) => {
  if (menuHandle === null || event.target.closest(".table-menu") || event.target === menuHandle) return;
  closeMenu();
});
grid.addEventListener("focusin", (event) => {
  if (event.target.classList.contains("table-cell")) focusedCell = event.target;
});
grid.addEventListener("pointerover", showHandles);
grid.addEventListener("pointerleave", () => {
  for (const button of grid.querySelectorAll(".table-handle.hovered")) button.classList.remove("hovered");
});
