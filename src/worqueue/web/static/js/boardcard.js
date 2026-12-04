// Draws one card of the board: its fields, its label chips, its ⋯ menu, the line of its suggestions, its click, and
// its drag.

import { keepDragsOffControls } from "./drag.js";
import { labelChips } from "./labels.js";
import { kindLabel } from "./queue.js";
import { closedName, isClosed, statusMark } from "./status.js";
import { suggestLine } from "./suggest.js";
import { taskMenu } from "./taskmenu.js";

// Returns the parts of a card's `card-meta`: its kind, bucket (when it has one), assignee, and due date (when it has
// one), in that order, without the field `without` ("bucket" or "assignee"; null for none).
export function metaFields(task, without = null) {
  const fields = { kind: kindLabel(task.kind), bucket: task.bucket, assignee: task.assignee, due: task.due };
  return Object.entries(fields)
    .filter(([key, value]) => key !== without && value !== null)
    .map(([, value]) => value);
}

// Returns one card: its head (a closed one with its mark, `card-closed`), its title, its label chips, its `card-meta`
// of `meta` (strings and elements, joined by " · "), the ⋯ menu at its top right, the line of `suggestion` (none for
// null), its click, and its drag. `onOpen(id)` runs on a click, `onLabel(name)` on a chip, `onBase(id)` on
// このタスクをもとに作る.
export function card(task, meta, suggestion, { onOpen, onLabel, onBase }) {
  const div = document.createElement("div");
  div.className = isClosed(task.status) ? "card card-closed" : "card";
  div.dataset.id = String(task.id);
  div.draggable = true;
  const head = document.createElement("div");
  head.className = "card-head muted";
  if (isClosed(task.status)) head.append(closedMark(task.status), " ");
  head.append(task.position === null ? String(task.id) : `#${task.position}  ${task.id}`);
  const title = document.createElement("div");
  title.className = "card-title";
  title.textContent = task.title;
  const line = document.createElement("div");
  line.className = "card-meta muted";
  meta.forEach((part, i) => line.append(...(i === 0 ? [part] : [" · ", part])));
  div.append(head, title, labelChips(task.labels, onLabel), line, taskMenu(() => onBase(task.id)));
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
