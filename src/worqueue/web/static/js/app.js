// Wires the page together: switches between the views and the filter in the URL's hash, loads them, and runs
// each write with its error shown and the page refreshed.

import { doneTask, editTask, getDone, getLabels, getQueue, moveTask } from "./api.js";
import { setUpAddForm } from "./addform.js";
import { createBoard } from "./board.js";
import { createDetail } from "./detail.js";
import { createFilterBar, hashOf, isFiltered, matches, NO_FILTER, parseHash, withLabel } from "./filter.js";
import { closeMenusOutside } from "./menu.js";
import { ratioText, renderQueue } from "./queue.js";

const errorBar = document.getElementById("error");
let view = "list";
let filter = NO_FILTER;
let labels = [];
let queue = { tasks: [], version: "none", taskVersions: {} };
let done = { tasks: [], total: 0, taskVersions: {} };
// Counts the reads of the view: only the latest one is drawn (see loadView).
let viewReads = 0;

// Shows a message in the error bar, or hides the bar for null.
function showError(message) {
  errorBar.textContent = message ?? "";
  errorBar.hidden = message === null;
}

// Shows the view and the filter of a hash, keeping the other when one is not given.
function go({ view: nextView = view, filter: nextFilter = filter }) {
  location.hash = hashOf(nextView, nextFilter);
}

// Adds a label to the filter (on a click of a chip).
function filterByLabel(name) {
  go({ filter: withLabel(filter, name) });
}

// Returns the tasks of the queue that match the filter.
const shownTasks = () => queue.tasks.filter((task) => matches(task, filter));

// Draws the filter bar, with the assignees of the queue to choose from.
function drawFilters() {
  const assignees = [...new Set(queue.tasks.map((task) => task.assignee))];
  filterBar.render(filter, { labels, assignees });
}

// Draws the list, the count, and the ratio (of the tasks that match the filter) from the queue read last.
function drawQueue() {
  const { tasks, version } = queue;
  const shown = shownTasks();
  // The rows and the version they are moved with come from the same read.
  renderQueue(document.getElementById("queue"), shown, tasks, {
    onOpen: openDetail,
    onMove: (id, before) => run(() => moveTask(id, version, before)),
    onLabel: filterByLabel,
  });
  const empty = document.getElementById("queue-empty");
  empty.hidden = shown.length > 0;
  empty.textContent = tasks.length === 0 ? "キューは空です" : "条件に合うタスクはありません";
  document.getElementById("count").textContent = isFiltered(filter)
    ? `${shown.length} 件 / 全 ${tasks.length} 件`
    : `${tasks.length} 件`;
  document.getElementById("ratio").textContent = ratioText(shown);
  drawFilters();
}

// Draws the board from the queue and the done tasks read last.
function drawBoard() {
  board.render({
    tasks: queue.tasks,
    shown: shownTasks(),
    status: filter.status,
    done: done.tasks,
    doneTotal: done.total,
    queueVersion: queue.version,
    taskVersions: { ...done.taskVersions, ...queue.taskVersions },
  });
}

// Reads the labels again, for the filter bar.
async function loadLabels() {
  labels = (await getLabels()).labels;
  drawFilters();
}

// Reads what the current view shows (the queue, and on the board the done tasks that match the filter) and
// draws it. Only the latest read is kept: one started for an earlier view or filter, answered after a later one,
// is dropped, so the page never shows tasks of a filter it no longer has.
async function loadView() {
  const mine = ++viewReads;
  const onBoard = view === "board";
  const [queueRead, doneRead] = await Promise.all([getQueue(), onBoard ? getDone(filter) : null]);
  if (mine !== viewReads) return;
  queue = { tasks: queueRead.tasks, version: queueRead.version, taskVersions: queueRead.task_versions };
  drawQueue();
  if (!onBoard) return;
  done = { tasks: doneRead.tasks, total: doneRead.total, taskVersions: doneRead.task_versions };
  drawBoard();
}

// Reads the current view, the labels, and the open task again.
async function refresh() {
  await Promise.all([loadView(), loadLabels(), detail.reload()]);
}

// Runs a write; on success hides the error and refreshes, on failure shows it (and refreshes after a 409).
async function run(action) {
  try {
    await action();
    showError(null);
    await refresh();
  } catch (error) {
    showError(error.message);
    if (error.status === 409) await refresh().catch(() => {});
  }
}

// Opens a task in the detail panel.
function openDetail(id) {
  detail.open(id).catch((error) => showError(error.message));
}

// Runs the write of a drop on the board, with the versions of the board as drawn (`drawn`): never those of a
// later read, which could match a file changed after the cards were drawn. A task without a version is sent
// as "none", which the server refuses.
function writeDrop(id, action, drawn) {
  if (action.kind === "move") return run(() => moveTask(id, drawn.queueVersion, action.before));
  const version = drawn.taskVersions[id] ?? "none";
  if (action.kind === "done") return run(() => doneTask(id, version, ""));
  return run(() => editTask(id, { version, status: action.status }));
}

// Shows the view and the filter the URL's hash names (the board for #kanban, the list otherwise) and reads it.
function showView() {
  ({ view, filter } = parseHash(location.hash));
  document.getElementById("list").hidden = view !== "list";
  document.getElementById("board").hidden = view !== "board";
  document.getElementById("view-list").setAttribute("aria-pressed", String(view === "list"));
  document.getElementById("view-board").setAttribute("aria-pressed", String(view === "board"));
  drawFilters();
  loadView().catch((error) => showError(error.message));
}

const detail = createDetail(run, showError);
const board = createBoard(document.getElementById("board"), {
  onOpen: openDetail,
  onDrop: writeDrop,
  onLabel: filterByLabel,
});
const filterBar = createFilterBar(document.getElementById("filters"), (next) => go({ filter: next }));
setUpAddForm(run);
closeMenusOutside();
document.getElementById("view-list").addEventListener("click", () => go({ view: "list" }));
document.getElementById("view-board").addEventListener("click", () => go({ view: "board" }));
window.addEventListener("hashchange", showView);
showView();
loadLabels().catch((error) => showError(error.message));
