// Draws the kanban board (one column per open status and one of the closed tasks) and turns drops of a card into a
// write: a move in the queue within a column, a status change between the open columns or out of the closed one
// (reopening), or done.

import { card, metaFields } from "./boardcard.js";
import { wireColumnDrop } from "./columndrop.js";
import { showsStatus } from "./filter.js";
import { moveTarget } from "./queue.js";
import { isClosed } from "./status.js";
import { suggestText } from "./suggest.js";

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

// Wires the board's columns once and returns {render(board)}. `board` is what was read for one drawing:
// {tasks, shown, status, closed, closedTotal, queueVersion, taskVersions, reasons}: `shown` the tasks of the queue
// that match the filter, `status` the filter's status (the columns shown: see showsStatus), `closed` the closed
// tasks shown and `closedTotal` how many match, `reasons` the suggestions (a Map of reasonsById), shown on the cards
// of the open columns. `onOpen(id)` runs on a click of a card, `onDrop(id, action, board)` on a drop that writes (see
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
    wireColumnDrop(column, allCards, (dragged, place) => {
      const action = dropAction(current, dragged, status, place);
      if (action !== null) onDrop(dragged, action, current);
    });
  }

  function render(board) {
    current = board;
    for (const column of columns) {
      const status = column.dataset.status;
      column.hidden = !showsStatus(board.status, status);
      const tasks = status === CLOSED ? board.closed : board.shown.filter((t) => t.status === status);
      column.querySelector(".column-count").textContent = String(status === CLOSED ? board.closedTotal : tasks.length);
      const suggestion = (task) => (status === CLOSED ? null : suggestText(task, board.reasons));
      const cards = tasks.map((task) => card(task, metaFields(task), suggestion(task), handlers));
      column.querySelector(".cards").replaceChildren(...cards);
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

// Returns every card of a column, from the top.
function allCards(column) {
  return [...column.querySelectorAll(".card")];
}
