// Draws the kanban board with the columns chosen above it: one column per open status and one of the closed tasks, or
// one per value of a field (see groupboard.js). Turns drops of a card on a status column into a write: a move in the
// queue within a column, a status change between the open columns or out of the closed one (reopening), or done.

import { card, metaFields } from "./boardcard.js";
import { createChoice } from "./boardchoice.js";
import { wireColumnDrop } from "./columndrop.js";
import { showsStatus } from "./filter.js";
import { createGroupColumns } from "./groupboard.js";
import { moveTarget } from "./queue.js";
import { isClosed } from "./status.js";
import { suggestText } from "./suggest.js";

// The `data-status` of the column of the closed tasks.
const CLOSED = "closed";
// The choice of the kind of the columns: by status (the default), by bucket, or by assignee (see createChoice).
const COLUMNS = { key: "worqueue.board.columns", attribute: "columns", kinds: ["status", "bucket", "assignee"] };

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

// Wires the board once and returns {render(board), columns()}: `columns()` is the kind of the columns chosen above the
// board ("status", "bucket", or "assignee"; see COLUMNS), and `onColumns()` runs when another is chosen.
// `board` is what was read for one drawing: {columns, tasks, shown, filter, closed, closedTotal, groups, queueVersion,
// taskVersions, reasons}: `columns` the kind of the columns it was read for, `shown` the tasks of the queue that match
// the filter, `filter` the filter (its status decides the status columns shown: see showsStatus), `closed` the closed
// tasks shown in the closed column and `closedTotal` how many match, `groups` those of the value columns (see
// createGroupColumns), `reasons` the suggestions (a Map of reasonsById), shown on the cards of the open tasks.
// `onOpen(id)` runs on a click of a card, `onDrop(id, action, board)` on a drop that writes (see dropAction and
// groupDropAction), with the board drawn when it was dropped, so the write carries the versions of the files as the
// cards show them. `onLabel(name)` runs on a click of a chip, `onBase(id)` on このタスクをもとに作る of a card's ⋯ menu.
export function createBoard(root, { onDrop, onColumns, ...handlers }) {
  const choice = createChoice(root.querySelector("#board-columns-choice"), COLUMNS, onColumns);
  const container = root.querySelector(".board-columns");
  const statusColumns = createStatusColumns(container, { onDrop, ...handlers });
  const groupColumns = createGroupColumns(container, root.querySelector(".board-empty"), { onDrop, ...handlers });

  function render(board) {
    container.dataset.columns = board.columns;
    if (board.columns === "status") {
      groupColumns.clear();
      statusColumns.render(board);
    } else {
      statusColumns.hide();
      groupColumns.render(board);
    }
  }

  return { render, columns: choice.kind };
}

// Wires the status columns of `container` once and returns {render(board), hide()} (see createBoard).
function createStatusColumns(container, { onDrop, ...handlers }) {
  let current = { tasks: [], shown: [], closed: [] };
  const columns = [...container.querySelectorAll(".column[data-status]")];

  for (const column of columns) {
    const status = column.dataset.status;
    wireColumnDrop(column, allCards, (dragged, place) => {
      const action = dropAction(current, dragged, status, place);
      if (action !== null) onDrop(dragged, action, current);
    });
  }

  // Hides the columns with their cards taken out, so that a card of the board found by its ID is one shown.
  function hide() {
    for (const column of columns) {
      column.hidden = true;
      column.querySelector(".cards").replaceChildren();
    }
  }

  function render(board) {
    current = board;
    for (const column of columns) {
      const status = column.dataset.status;
      column.hidden = !showsStatus(board.filter.status, status);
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

  return { render, hide };
}

// Returns every card of a column, from the top.
function allCards(column) {
  return [...column.querySelectorAll(".card")];
}
