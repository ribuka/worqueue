// Draws the kanban board (one column per open status and one of the closed tasks) and turns drops of a card into a
// write: a move in the queue within a column, a status change between the open columns or out of the closed one
// (reopening), or done.

import { keepDragsOffControls } from "./drag.js";
import { labelChips } from "./labels.js";
import { kindLabel, moveTarget } from "./queue.js";
import { closedName, isClosed, statusMark } from "./status.js";
import { suggestLine, suggestText } from "./suggest.js";
import { taskMenu } from "./taskmenu.js";

// The `data-status` of the column of the closed tasks.
const CLOSED = "closed";

// Returns the write for a drop of task `draggedId` on the column of `status` (an open status or "closed") at
// `place`, or null for none: {kind: "move", before}, {kind: "status", status}, or {kind: "done"}.
// `board` is {tasks, shown, closed}: the queue from the top, those of it shown, and the closed tasks shown. Within a
// column, the cards shown are the column's (see moveTarget).
export function dropAction(board, draggedId, status, place) {
  const dragged = [...board.tasks, ...board.closed].find((t) => t.id === draggedId);
  if (dragged === undefined) return null;
  if (status === CLOSED) return isClosed(dragged.status) ? null : { kind: "done" };
  if (dragged.status !== status) return { kind: "status", status };
  const column = board.shown.filter((t) => t.status === status);
  const before = moveTarget(column, board.tasks, draggedId, place);
  return before === undefined ? null : { kind: "move", before };
}

// Returns whether the board shows the column of `column` (an open status or "closed") for the filter's status:
// every column for null (the open tasks: the board shows the whole flow), only the closed one for a status of the
// closed tasks, and only its own column for an open status.
function showsColumn(column, status) {
  if (status === null) return true;
  return column === CLOSED ? status === CLOSED || isClosed(status) : column === status;
}

// Wires the board's columns once and returns {render(board)}. `board` is what was read for one drawing:
// {tasks, shown, status, closed, closedTotal, queueVersion, taskVersions, reasons}: `shown` the tasks of the queue
// that match the filter, `status` the filter's status (see showsColumn), `closed` the closed tasks shown and
// `closedTotal` how many match, `reasons` the suggestions (a Map of reasonsById), shown on the cards of the open
// columns. `onOpen(id)` runs on a click of a card, `onDrop(id, action, board)` on a drop that writes (see
// dropAction), with the board drawn when it was dropped, so the write carries the versions of the files as the
// cards show them. `onLabel(name)` runs on a click of a chip, `onBase(id)` on このタスクをもとに作る of a card's ⋯ menu.
export function createBoard(root, { onDrop, ...handlers }) {
  let current = {
    tasks: [],
    shown: [],
    status: null,
    closed: [],
    closedTotal: 0,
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
      column.hidden = !showsColumn(status, board.status);
      const tasks = status === CLOSED ? board.closed : board.shown.filter((t) => t.status === status);
      column.querySelector(".column-count").textContent = String(status === CLOSED ? board.closedTotal : tasks.length);
      const suggestion = (task) => (status === CLOSED ? null : suggestText(task, board.reasons));
      column.querySelector(".cards").replaceChildren(...tasks.map((task) => card(task, suggestion(task), handlers)));
      const more = column.querySelector(".more");
      if (more !== null) {
        const hidden = board.closedTotal - board.closed.length;
        more.hidden = hidden <= 0;
        more.textContent = `ほか ${hidden} 件`;
      }
    }
  }

  return { render };
}

// Returns one card: its fields (a closed one with its mark) and label chips, the ⋯ menu at its top right, the line of
// `suggestion` (none for null), its click, and its drag.
function card(task, suggestion, { onOpen, onLabel, onBase }) {
  const div = document.createElement("div");
  div.className = "card";
  div.dataset.id = String(task.id);
  div.draggable = true;
  const head = document.createElement("div");
  head.className = "card-head muted";
  if (isClosed(task.status)) head.append(closedMark(task.status), " ");
  head.append(task.position === null ? String(task.id) : `#${task.position}  ${task.id}`);
  const title = document.createElement("div");
  title.className = "card-title";
  title.textContent = task.title;
  const meta = document.createElement("div");
  meta.className = "card-meta muted";
  meta.textContent = [kindLabel(task.kind), task.assignee, task.due].filter((v) => v !== null).join(" · ");
  div.append(head, title, labelChips(task.labels, onLabel), meta, taskMenu(() => onBase(task.id)));
  if (suggestion !== null) div.append(suggestLine("card-suggest", suggestion));
  div.addEventListener("click", () => onOpen(task.id));
  keepDragsOffControls(div);
  div.addEventListener("dragstart", (event) => {
    event.dataTransfer.setData("text/plain", String(task.id));
    event.dataTransfer.effectAllowed = "move";
  });
  return div;
}

// Returns the mark of how a closed task ended (✓ for done, ⊘ for canceled), named by its word (完了, 中止) in its
// `title` and `aria-label`.
function closedMark(status) {
  const span = document.createElement("span");
  span.className = `card-state status-${status}`;
  span.textContent = statusMark(status);
  span.title = closedName(status);
  span.setAttribute("aria-label", closedName(status));
  return span;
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
