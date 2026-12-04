// Draws the queue as a list of items (the title with its label chips and its ⋯ menu, a line of details, and a line
// of its suggestions if any), the ratio of the kinds, and reports drops of an item on another.

import { keepDragsOffControls } from "./drag.js";
import { labelChips } from "./labels.js";
import { statusText } from "./status.js";
import { suggestLine, suggestText } from "./suggest.js";
import { taskMenu } from "./taskmenu.js";

const KIND_LABELS = { manage: "管理", implement: "実装" };

// Returns the label of a kind (管理 or 実装).
export function kindLabel(kind) {
  return KIND_LABELS[kind] ?? kind;
}

// Returns how many of the tasks are manage tasks and how many implement tasks: {manage, implement}.
export function ratioCounts(tasks) {
  return {
    manage: tasks.filter((t) => t.kind === "manage").length,
    implement: tasks.filter((t) => t.kind === "implement").length,
  };
}

// Returns the text of the ratio of manage to implement tasks, e.g. "管理 1（33%） / 実装 2（67%）".
export function ratioText(tasks) {
  const { manage, implement } = ratioCounts(tasks);
  const total = manage + implement;
  if (total === 0) return "管理 0 / 実装 0";
  const percent = (n) => Math.round((n / total) * 100);
  return `管理 ${manage}（${percent(manage)}%） / 実装 ${implement}（${percent(implement)}%）`;
}

// Returns the ID to put the dragged task before (null for the bottom of the queue), or undefined when it would
// not move. `visible` is the tasks shown together (a column of the board), in queue order; `tasks` is the whole
// queue from the top; `place` is the index in `visible` before which it was dropped (its length for after the last).
export function moveTarget(visible, tasks, draggedId, place) {
  const from = visible.findIndex((t) => t.id === draggedId);
  if (from < 0 || place === from || place === from + 1) return undefined;
  if (place < visible.length) return visible[place].id;
  // After the last one shown: before the task that follows it in the queue without the dragged one.
  const rest = tasks.filter((t) => t.id !== draggedId);
  const next = rest[rest.findIndex((t) => t.id === visible[visible.length - 1].id) + 1];
  return next === undefined ? null : next.id;
}

// Fills the list with one item per task of `visible` (the tasks that match the filter, in queue order; `tasks` is
// the whole queue), with the suggestions of `reasons` (a Map of reasonsById). `onMove(id, before)` runs on a drop;
// `onOpen`, `onLabel`, and `onBase` as taskRow says.
export function renderQueue(list, visible, tasks, reasons, { onMove, ...handlers }) {
  list.replaceChildren(...visible.map((task) => item(task, suggestText(task, reasons), handlers)));
  for (const [index, li] of [...list.children].entries()) {
    wireDrop(li, (dragged, upper) => moveTarget(visible, tasks, dragged, upper ? index : index + 1), onMove);
  }
}

// Returns one row of the list: the title and its chips with the ⋯ menu at the right end, the line of details below
// them, and its click. `onOpen(id)` runs on a click, `onLabel(name)` on a chip, `onBase(id)` on このタスクをもとに作る.
export function taskRow(task, { onOpen, onLabel, onBase }) {
  const li = document.createElement("li");
  li.className = "issue";
  li.dataset.id = String(task.id);
  const head = document.createElement("div");
  head.className = "issue-head";
  const title = document.createElement("span");
  title.className = "issue-title";
  title.textContent = task.title;
  head.append(title, labelChips(task.labels, onLabel), taskMenu(() => onBase(task.id)));
  li.append(head, detailsLine(task));
  li.addEventListener("click", () => onOpen(task.id));
  return li;
}

// Returns one item of the queue: its row (see taskRow), the line of `suggestion` below it (none for null), and its
// drag.
function item(task, suggestion, handlers) {
  const li = taskRow(task, handlers);
  li.draggable = true;
  if (suggestion !== null) li.append(suggestLine("issue-suggest", suggestion));
  keepDragsOffControls(li);
  li.addEventListener("dragstart", (event) => {
    event.dataTransfer.setData("text/plain", String(task.id));
    event.dataTransfer.effectAllowed = "move";
  });
  return li;
}

// Returns the line `#<position> · ID <id> · <status> · <kind> · <bucket> · <assignee>` (without the position out of
// the queue, a closed status with its mark, without the bucket when it has none), with ` · 期限 <due>` if it has one.
function detailsLine(task) {
  const div = document.createElement("div");
  div.className = "issue-meta muted";
  const status = document.createElement("span");
  status.className = `status status-${task.status}`;
  status.textContent = statusText(task.status);
  const place = task.position === null ? [] : [`#${task.position}`];
  const bucket = task.bucket === null ? [] : [task.bucket];
  const parts = [...place, `ID ${task.id}`, status, kindLabel(task.kind), ...bucket, task.assignee];
  if (task.due !== null) parts.push(`期限 ${task.due}`);
  parts.forEach((part, i) => div.append(...(i === 0 ? [part] : [" · ", part])));
  return div;
}

// Wires the drop on an item: before it on its upper half, before the next one on its lower half.
// `target(draggedId, upper)` returns the move's `before`, or undefined for none.
function wireDrop(li, target, onMove) {
  li.addEventListener("dragover", (event) => {
    event.preventDefault();
    const upper = isUpperHalf(li, event);
    li.classList.toggle("drop-before", upper);
    li.classList.toggle("drop-after", !upper);
  });
  li.addEventListener("dragleave", () => li.classList.remove("drop-before", "drop-after"));
  li.addEventListener("drop", (event) => {
    event.preventDefault();
    li.classList.remove("drop-before", "drop-after");
    const dragged = Number(event.dataTransfer.getData("text/plain"));
    const before = target(dragged, isUpperHalf(li, event));
    if (before !== undefined) onMove(dragged, before);
  });
}

// Returns whether the pointer of a drag event is in the upper half of the item.
function isUpperHalf(li, event) {
  const rect = li.getBoundingClientRect();
  return event.clientY < rect.top + rect.height / 2;
}
