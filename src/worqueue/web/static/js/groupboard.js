// Draws the board's columns of the values of a field (one per bucket or one per assignee of the queue: its open tasks
// in queue order with their status, and its closed tasks in an accordion at its end) and turns drops of a card into a
// write: the field changed between columns, a move in the queue within one.

import { card, metaFields } from "./boardcard.js";
import { wireColumnDrop } from "./columndrop.js";
import { assigneesOf, assigneeText, bucketsOf, isClosedFilter, NO_BUCKET } from "./filter.js";
import { moveTarget } from "./queue.js";
import { isClosed, statusText } from "./status.js";
import { suggestText } from "./suggest.js";

// Returns the value of a task in the columns of `field` ("bucket" or "assignee"): its bucket (NO_BUCKET for none) or
// its assignee.
export function valueOf(field, task) {
  return field === "bucket" ? (task.bucket ?? NO_BUCKET) : task.assignee;
}

// Returns the values of the columns of `field`, from the left: the filter's value of the field alone when it has one,
// else those of the open tasks of the queue (`tasks`) whatever the filter: the buckets in the order of sort() and
// NO_BUCKET last (see bucketsOf), or the assignees with me first (see assigneesOf).
export function columnValues(field, tasks, filter) {
  if (filter[field] !== null) return [filter[field]];
  return field === "bucket" ? bucketsOf(tasks) : assigneesOf(tasks);
}

// Returns the write that gives a task the value `value` of `field` ("bucket" or "assignee"): {kind: "field", field,
// value}, with null for the bucket of NO_BUCKET.
export function fieldAction(field, value) {
  return { kind: "field", field, value: field === "bucket" && value === NO_BUCKET ? null : value };
}

// Returns the write for a drop of task `draggedId` on the column of `value` at `place` (the index among its open
// tasks' cards), or null for none: {kind: "field", field, value} (null for the bucket of NO_BUCKET) on another column,
// {kind: "move", before} within the column of an open task. `board` is as createGroupColumns's render takes it.
export function groupDropAction(board, draggedId, value, place) {
  const closed = [...board.groups.values()].flatMap((group) => group.tasks);
  const dragged = [...board.tasks, ...closed].find((t) => t.id === draggedId);
  if (dragged === undefined) return null;
  const field = board.columns;
  if (valueOf(field, dragged) !== value) return fieldAction(field, value);
  if (isClosed(dragged.status)) return null;
  const column = board.shown.filter((t) => valueOf(field, t) === value);
  const before = moveTarget(column, board.tasks, draggedId, place);
  return before === undefined ? null : { kind: "move", before };
}

// Wires the value columns in `container` (after the status columns) and returns {render(board), clear()}. `empty` is
// shown instead of the columns when there is no value. `board` is what was read for one drawing: {columns, tasks,
// shown, filter, groups, queueVersion, taskVersions, reasons}: `columns` the field ("bucket" or "assignee"), `tasks`
// the queue from the top, `shown` those of it that match the filter, `groups` the closed tasks of each value shown
// (a Map of the value to {total, tasks}; empty when they were not read), `reasons` the suggestions (a Map of
// reasonsById). `onDrop(id, action, board)` runs on a drop that writes (see groupDropAction), with the board drawn when
// it was dropped; `onOpen`, `onLabel`, and `onBase` as card says. Which accordions are open is kept on the page, by the
// field and the value, while the columns are drawn again.
export function createGroupColumns(container, empty, { onDrop, ...handlers }) {
  let current = null;
  const opened = new Set();

  function clear() {
    for (const column of container.querySelectorAll(":scope > .column[data-group]")) column.remove();
    empty.hidden = true;
  }

  function render(board) {
    clear();
    current = board;
    const values = columnValues(board.columns, board.tasks, board.filter);
    empty.hidden = values.length > 0;
    container.append(...values.map((value) => column(board, value)));
  }

  // Returns the column of one value: its heading with its count, its cards, and its closed tasks (by the filter's
  // status: in an accordion for the open tasks', none for an open status, as its cards for a closed one).
  function column(board, value) {
    const div = element("div", "column");
    div.dataset.group = value;
    const count = element("span", "column-count");
    const heading = element("h2");
    heading.append(board.columns === "assignee" ? assigneeText(value) : value, " ", count);
    const cards = element("div", "cards");
    div.append(heading, cards);
    const closed = board.groups.get(value) ?? { total: 0, tasks: [] };
    const toCard = (task) => groupCard(board, task);
    if (isClosedFilter(board.filter)) {
      cards.append(...closed.tasks.map(toCard));
      count.textContent = String(closed.total);
      if (closed.total > closed.tasks.length) div.append(more(closed));
    } else {
      const open = board.shown.filter((task) => valueOf(board.columns, task) === value);
      cards.append(...open.map(toCard));
      count.textContent = String(open.length);
      if (board.filter.status === null && closed.total > 0) div.append(accordion(`${board.columns}\n${value}`, closed));
    }
    wireColumnDrop(div, openCards, (dragged, place) => {
      const action = groupDropAction(current, dragged, value, place);
      if (action !== null) onDrop(dragged, action, current);
    });
    return div;
  }

  // Returns the accordion of a column's closed tasks (`closed`: {total, tasks}), folded unless it was opened under
  // `key` (see `opened`).
  function accordion(key, closed) {
    const details = element("details", "column-closed");
    details.open = opened.has(key);
    details.addEventListener("toggle", () => {
      if (details.open) opened.add(key);
      else opened.delete(key);
    });
    const summary = element("summary");
    summary.textContent = `closed ${closed.total} 件`;
    const cards = element("div", "cards");
    cards.append(...closed.tasks.map((task) => groupCard(current, task)));
    details.append(summary, cards);
    if (closed.total > closed.tasks.length) details.append(more(closed));
    return details;
  }

  // Returns the card of a task in a value column: an open one with its status first in `card-meta` and its
  // suggestions, and without the column's field in `card-meta`.
  function groupCard(board, task) {
    const fields = metaFields(task, board.columns);
    if (isClosed(task.status)) return card(task, fields, null, handlers);
    return card(task, [statusSpan(task.status), ...fields], suggestText(task, board.reasons), handlers);
  }

  return { render, clear };
}

// Returns the cards of a column's open tasks (out of its accordion), from the top: those a drop is placed among.
function openCards(column) {
  return [...column.querySelectorAll(":scope > .cards > .card:not(.card-closed)")];
}

// Returns the line of the closed tasks not shown: `ほか <n> 件`.
function more({ total, tasks }) {
  const p = element("p", "more muted");
  p.textContent = `ほか ${total - tasks.length} 件`;
  return p;
}

// Returns the status of an open task, colored by its class.
function statusSpan(status) {
  const span = element("span", `status status-${status}`);
  span.textContent = statusText(status);
  return span;
}

// Returns a new element of `tag` with `className` (none for undefined).
function element(tag, className) {
  const node = document.createElement(tag);
  if (className !== undefined) node.className = className;
  return node;
}
