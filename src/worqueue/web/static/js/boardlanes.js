// Draws the board's lanes (swimlanes) under the status columns: one row per value of a field (one per bucket or one per
// assignee of the queue), with a cell per status column shown holding the tasks of the value and the status, folded
// by its heading. Turns drops of a card on a cell into a write: the status changed along a lane, the field changed
// down a column, a move in the queue within a cell, and none on another lane and another column.

import { card, metaFields } from "./boardcard.js";
import { canFold } from "./closedfold.js";
import { wireColumnDrop } from "./columndrop.js";
import { assigneeText, showsStatus } from "./filter.js";
import { columnValues, fieldAction, valueOf } from "./groupboard.js";
import { isClosed, OPEN_STATUSES } from "./status.js";
import { CLOSED, dropAction } from "./statusdrop.js";
import { suggestText } from "./suggest.js";

// Returns the column of a task on the lanes: its status when it is open, CLOSED otherwise.
const columnOf = (task) => (isClosed(task.status) ? CLOSED : task.status);

// Returns the closed tasks of the lanes' cells (those of every value).
const closedOf = (board) => [...board.groups.values()].flatMap((group) => group.tasks);

// Returns the task `id` of the lanes (open or closed), or undefined.
function taskOf(board, id) {
  return [...board.tasks, ...closedOf(board)].find((t) => t.id === id);
}

// Returns whether a drop of `task` on the cell of the lane `lane` and the column `status` would change both its value
// and its status (a diagonal drop): such a drop writes nothing.
function isDiagonal(board, task, lane, status) {
  return valueOf(board.rows, task) !== lane && columnOf(task) !== status;
}

// Returns the write for a drop of task `draggedId` on the cell of the lane `lane` and the column `status` (an open
// status or "closed") at `place` (the index among the cell's cards), or null for none: within the task's lane, as
// dropAction says with the lane's cards (a status change, done, or a move in the queue within the cell); within its
// column, the lane's value of the field (see fieldAction); none on another lane and another column. `board` is as
// createLanes's render takes it.
export function laneDropAction(board, draggedId, lane, status, place) {
  const dragged = taskOf(board, draggedId);
  if (dragged === undefined || isDiagonal(board, dragged, lane, status)) return null;
  if (valueOf(board.rows, dragged) !== lane) return fieldAction(board.rows, lane);
  const shown = board.shown.filter((t) => valueOf(board.rows, t) === lane);
  return dropAction({ tasks: board.tasks, shown, closed: closedOf(board) }, draggedId, status, place);
}

// Wires the lanes in `container` (after the status columns, which are hidden while the lanes are shown) and returns
// {render(board), clear()}. `board` is what was read for one drawing: {rows, tasks, shown, filter, closedTotal, groups,
// queueVersion, taskVersions, reasons}: `rows` the field of the lanes ("bucket" or "assignee"), `tasks` the queue from
// the top, `shown` those of it that match the filter, `filter` the filter (its status decides the status columns shown:
// see showsStatus), `closedTotal` how many closed tasks match it, `groups` the closed tasks of each value shown (a Map
// of the value to {total, tasks}; empty when they were not read), `reasons` the suggestions (a Map of reasonsById).
// `onDrop(id, action, board)` runs on a drop that writes (see laneDropAction), with the board drawn when it was
// dropped; `onOpen`, `onLabel`, and `onBase` as card says. Which lanes are folded is kept on the page, by the field and
// the value, while the lanes are drawn again. `fold` folds the closed column: its heading and each lane's cell of it
// (see createClosedFold).
export function createLanes(container, fold, { onDrop, ...handlers }) {
  let current = null;
  // The ID of the card dragged now: dragover cannot read the drag's data, and a cell takes no diagonal drop.
  let dragged = null;
  const folded = new Set();

  function clear() {
    container.querySelector(":scope > .lanes")?.remove();
  }

  function render(board) {
    clear();
    current = board;
    const statuses = [...OPEN_STATUSES, CLOSED].filter((status) => showsStatus(board.filter.status, status));
    const values = columnValues(board.rows, board.tasks, board.filter);
    const lanes = element("div", "lanes");
    lanes.append(header(board, statuses, lanes));
    if (values.length === 0) lanes.append(element("p", "board-empty muted", "キューは空です"));
    lanes.append(...values.map((value) => lane(board, statuses, value)));
    lanes.addEventListener("dragstart", (event) => {
      const dragging = event.target instanceof Element ? event.target.closest(".card") : null;
      dragged = dragging === null ? null : Number(dragging.dataset.id);
    });
    lanes.addEventListener("dragend", () => {
      dragged = null;
    });
    container.append(lanes);
  }

  // Returns the row of the columns' headings: the status (or closed) and its count, as on the status columns. The
  // closed heading holds the button that folds the closed column of `lanes`.
  function header(board, statuses, lanes) {
    const div = element("div", "lane-header");
    for (const status of statuses) {
      const count = element("span", "column-count");
      const open = board.shown.filter((t) => t.status === status).length;
      count.textContent = String(status === CLOSED ? board.closedTotal : open);
      const heading = element("h2");
      heading.dataset.status = status;
      heading.append(status, " ", count);
      if (status === CLOSED) fold.render(lanes, heading, canFold(board.filter.status));
      div.append(heading);
    }
    return div;
  }

  // Returns the lane of one value: its heading with its counts (see laneCount), then its cells, open unless it was
  // folded under its field and value (see `folded`).
  function lane(board, statuses, value) {
    const key = `${board.rows}\n${value}`;
    const details = element("details", "lane");
    details.dataset.lane = value;
    details.open = !folded.has(key);
    details.addEventListener("toggle", () => {
      if (details.open) folded.delete(key);
      else folded.add(key);
    });
    const open = board.shown.filter((t) => valueOf(board.rows, t) === value);
    const closed = board.groups.get(value) ?? { total: 0, tasks: [] };
    const tasksOf = (status) => (status === CLOSED ? closed.tasks : open.filter((t) => t.status === status));
    const summary = element("summary", "lane-head");
    const name = element("span", "lane-name", board.rows === "assignee" ? assigneeText(value) : value);
    summary.append(name, element("span", "lane-count muted", laneCount(statuses, tasksOf, closed)));
    const cells = element("div", "lane-cells");
    cells.append(...statuses.map((status) => cell(board, value, status, tasksOf(status), closed.total)));
    details.append(summary, cells);
    return details;
  }

  // Returns the cell of the lane `lane` and the column `status`: the cards of `tasks` (without the lane's field in
  // `card-meta`), and in the closed column `ほか <n> 件` when `closedTotal` is more than those shown.
  function cell(board, lane, status, tasks, closedTotal) {
    const div = element("div", "cell");
    div.dataset.status = status;
    const suggestion = (task) => (status === CLOSED ? null : suggestText(task, board.reasons));
    const cards = element("div", "cards");
    cards.append(...tasks.map((task) => card(task, metaFields(task, board.rows), suggestion(task), handlers)));
    div.append(cards);
    if (status === CLOSED) {
      const more = element("p", "more muted", `ほか ${closedTotal - tasks.length} 件`);
      more.hidden = closedTotal <= tasks.length;
      div.append(more);
    }
    const accepts = () => {
      const task = taskOf(current, dragged);
      return task !== undefined && !isDiagonal(current, task, lane, status);
    };
    const onDropAt = (id, place) => {
      const action = laneDropAction(current, id, lane, status, place);
      if (action !== null) onDrop(id, action, current);
    };
    wireColumnDrop(div, allCards, onDropAt, accepts);
    return div;
  }

  return { render, clear };
}

// Returns the text of a lane's count: `<n> 件` of its open tasks in the cells shown (`tasksOf(status)` gives a cell's
// tasks), then ` · closed <m> 件` of its closed tasks (`closed`: {total, tasks}) when the closed column is shown.
function laneCount(statuses, tasksOf, closed) {
  const open = statuses.filter((status) => status !== CLOSED).reduce((sum, status) => sum + tasksOf(status).length, 0);
  return statuses.includes(CLOSED) ? `${open} 件 · closed ${closed.total} 件` : `${open} 件`;
}

// Returns every card of a cell, from the top.
function allCards(cell) {
  return [...cell.querySelectorAll(".card")];
}

// Returns a new element of `tag` with `className` (none for undefined) and `text`.
function element(tag, className, text = "") {
  const node = document.createElement(tag);
  if (className !== undefined) node.className = className;
  node.textContent = text;
  return node;
}
