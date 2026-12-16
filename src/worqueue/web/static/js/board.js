// Draws the kanban board with the columns and the rows chosen above it: one column per open status and one of the
// closed tasks (their drops are turned into writes by statusdrop.js), across the lanes of a field when rows are chosen
// (see boardlanes.js), or one column per value of a field (see groupboard.js).

import { card, metaFields } from "./boardcard.js";
import { createChoice } from "./boardchoice.js";
import { createLanes } from "./boardlanes.js";
import { canFold, createClosedFold } from "./closedfold.js";
import { wireColumnDrop } from "./columndrop.js";
import { showsStatus } from "./filter.js";
import { createGroupColumns } from "./groupboard.js";
import { CLOSED, dropAction } from "./statusdrop.js";
import { suggestText } from "./suggest.js";

// The choice of the kind of the columns: by status (the default), by bucket, or by assignee (see createChoice).
const COLUMNS = { key: "worqueue.board.columns", attribute: "columns", kinds: ["status", "bucket", "assignee"] };
// The choice of the kind of the rows of the status columns: none (the default), by bucket, or by assignee.
const ROWS = { key: "worqueue.board.rows", attribute: "rows", kinds: ["none", "bucket", "assignee"] };
// The title of the choice of the rows while the columns are not by status, when it cannot be pressed.
const ROWS_DISABLED = "列が状態のときだけ選べます";

// Wires the board once and returns {render(board), columns(), rows()}: `columns()` is the kind of the columns chosen
// above the board ("status", "bucket", or "assignee"; see COLUMNS) and `rows()` that of the rows drawn with them
// ("none", "bucket", or "assignee"; see ROWS): the one chosen while the columns are by status, "none" otherwise (the
// one chosen is kept). `onChoice()` runs when another kind of the columns or of the rows is chosen.
// `board` is what was read for one drawing: {columns, rows, tasks, shown, filter, closed, closedTotal, groups,
// queueVersion, taskVersions, reasons}: `columns` and `rows` the kinds it was read for, `shown` the tasks of the queue
// that match the filter, `filter` the filter (its status decides the status columns shown: see showsStatus), `closed`
// the closed tasks shown in the closed column and `closedTotal` how many match, `groups` those of the value columns or
// the lanes (see createGroupColumns and createLanes), `reasons` the suggestions (a Map of reasonsById), shown on the
// cards of the open tasks. `onOpen(id)` runs on a click of a card, `onDrop(id, action, board)` on a drop that writes
// (see dropAction, groupDropAction, and laneDropAction), with the board drawn when it was dropped, so the write carries
// the versions of the files as the cards show them. `onLabel(name)` runs on a click of a chip, `onBase(id)` on
// このタスクをもとに作る of a card's ⋯ menu.
export function createBoard(root, { onDrop, onChoice, ...handlers }) {
  const columnsChoice = createChoice(root.querySelector("#board-columns-choice"), COLUMNS, onChoice);
  const rowsChoice = createChoice(root.querySelector("#board-rows-choice"), ROWS, onChoice);
  const container = root.querySelector(".board-columns");
  const fold = createClosedFold();
  const statusColumns = createStatusColumns(container, fold, { onDrop, ...handlers });
  const groupColumns = createGroupColumns(container, root.querySelector(".board-empty"), { onDrop, ...handlers });
  const lanes = createLanes(container, fold, { onDrop, ...handlers });

  function render(board) {
    container.dataset.columns = board.columns;
    rowsChoice.disable(board.columns === "status" ? null : ROWS_DISABLED);
    if (board.columns !== "status") {
      lanes.clear();
      statusColumns.hide();
      groupColumns.render(board);
    } else if (board.rows !== "none") {
      groupColumns.clear();
      statusColumns.hide();
      lanes.render(board);
    } else {
      groupColumns.clear();
      lanes.clear();
      statusColumns.render(board);
    }
  }

  const rows = () => (columnsChoice.kind() === "status" ? rowsChoice.kind() : "none");
  return { render, columns: columnsChoice.kind, rows };
}

// Wires the status columns of `container` once and returns {render(board), hide()} (see createBoard); `fold` folds
// their closed column (see createClosedFold).
function createStatusColumns(container, fold, { onDrop, ...handlers }) {
  let current = { tasks: [], shown: [], closed: [] };
  const columns = [...container.querySelectorAll(".column[data-status]")];
  const closedHeading = container.querySelector(`.column[data-status="${CLOSED}"] > h2`);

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
    fold.render(container, closedHeading, false);
  }

  function render(board) {
    current = board;
    fold.render(container, closedHeading, canFold(board.filter.status));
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
