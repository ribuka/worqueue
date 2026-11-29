// Draws the kanban board (one column per status) and turns drops of a card into a write:
// a move in the queue within a column, a status change between columns, or done.

import { keepDragsOffChips, labelChips } from "./labels.js";
import { kindLabel, moveTarget } from "./queue.js";
import { suggestLine, suggestText } from "./suggest.js";

const DONE = "done";

// Returns the write for a drop of task `draggedId` on the column of `status` at `place`, or null for none:
// {kind: "move", before}, {kind: "status", status}, or {kind: "done"}.
// `board` is {tasks, shown, done}: the queue from the top, those of it shown, and the done tasks shown. Within a
// column, the cards shown are the column's (see moveTarget).
export function dropAction(board, draggedId, status, place) {
  const dragged = [...board.tasks, ...board.done].find((t) => t.id === draggedId);
  if (dragged === undefined) return null;
  if (dragged.status === status) {
    if (status === DONE) return null;
    const column = board.shown.filter((t) => t.status === status);
    const before = moveTarget(column, board.tasks, draggedId, place);
    return before === undefined ? null : { kind: "move", before };
  }
  return status === DONE ? { kind: "done" } : { kind: "status", status };
}

// Wires the board's columns once and returns {render(board)}. `board` is what was read for one drawing:
// {tasks, shown, status, done, doneTotal, queueVersion, taskVersions, reasons}: `shown` the tasks of the queue that
// match the filter, `status` the filter's status (only its column is shown) or null, `reasons` the suggestions (a
// Map of reasonsById), shown on the cards of the columns but done. `onOpen(id)` runs on a click of
// a card not done, `onDrop(id, action, board)` on a drop that writes (see dropAction), with the board drawn when
// it was dropped, so the write carries the versions of the files as the cards show them. `onLabel(name)` runs on
// a click of a chip.
export function createBoard(root, { onOpen, onDrop, onLabel }) {
  let current = {
    tasks: [],
    shown: [],
    status: null,
    done: [],
    doneTotal: 0,
    queueVersion: "none",
    taskVersions: {},
    reasons: new Map(),
  };
  const columns = [...root.querySelectorAll(".column")];

  for (const column of columns) {
    const status = column.dataset.status;
    column.addEventListener("dragover", (event) => {
      event.preventDefault();
      showDropLine(column, placeOf(column, event));
    });
    column.addEventListener("dragleave", (event) => {
      if (!column.contains(event.relatedTarget)) clearDropLine(column);
    });
    column.addEventListener("drop", (event) => {
      event.preventDefault();
      clearDropLine(column);
      const dragged = Number(event.dataTransfer.getData("text/plain"));
      const action = dropAction(current, dragged, status, placeOf(column, event));
      if (action !== null) onDrop(dragged, action, current);
    });
  }

  function render(board) {
    current = board;
    for (const column of columns) {
      const status = column.dataset.status;
      column.hidden = board.status !== null && status !== board.status;
      const tasks = status === DONE ? board.done : board.shown.filter((t) => t.status === status);
      column.querySelector(".column-count").textContent = String(status === DONE ? board.doneTotal : tasks.length);
      const suggestion = (task) => (status === DONE ? null : suggestText(task, board.reasons));
      column.querySelector(".cards").replaceChildren(...tasks.map((task) => card(task, suggestion(task), onOpen, onLabel)));
      const more = column.querySelector(".more");
      if (more !== null) {
        const hidden = board.doneTotal - board.done.length;
        more.hidden = hidden <= 0;
        more.textContent = `ほか ${hidden} 件`;
      }
    }
  }

  return { render };
}

// Returns one card: its fields and label chips, the line of `suggestion` (none for null), its click (unless done),
// and its drag.
function card(task, suggestion, onOpen, onLabel) {
  const div = document.createElement("div");
  div.className = "card";
  div.dataset.id = String(task.id);
  div.draggable = true;
  const head = document.createElement("div");
  head.className = "card-head muted";
  head.textContent = task.position === null ? String(task.id) : `#${task.position}  ${task.id}`;
  const title = document.createElement("div");
  title.className = "card-title";
  title.textContent = task.title;
  const meta = document.createElement("div");
  meta.className = "card-meta muted";
  meta.textContent = [kindLabel(task.kind), task.assignee, task.due].filter((v) => v !== null).join(" · ");
  div.append(head, title, labelChips(task.labels, onLabel), meta);
  if (suggestion !== null) div.append(suggestLine("card-suggest", suggestion));
  if (task.status !== DONE) div.addEventListener("click", () => onOpen(task.id));
  keepDragsOffChips(div);
  div.addEventListener("dragstart", (event) => {
    event.dataTransfer.setData("text/plain", String(task.id));
    event.dataTransfer.effectAllowed = "move";
  });
  return div;
}

// Returns the index in the column before which a drop at the pointer goes: the number of cards whose middle is above it.
function placeOf(column, event) {
  const cards = [...column.querySelectorAll(".card")];
  return cards.filter((c) => {
    const rect = c.getBoundingClientRect();
    return rect.top + rect.height / 2 < event.clientY;
  }).length;
}

// Marks the column as the drop target, with a line before the card at `place` (or after the last card).
function showDropLine(column, place) {
  clearDropLine(column);
  column.classList.add("drop-target");
  const cards = column.querySelectorAll(".card");
  if (place < cards.length) cards[place].classList.add("drop-before");
  else if (cards.length > 0) cards[cards.length - 1].classList.add("drop-after");
}

// Removes the marks of showDropLine.
function clearDropLine(column) {
  column.classList.remove("drop-target");
  for (const c of column.querySelectorAll(".drop-before, .drop-after")) c.classList.remove("drop-before", "drop-after");
}
