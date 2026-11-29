// Wires the page together: switches between the views and the filter in the URL's hash, loads them, and runs
// each write with its error shown and the page refreshed.

import { closeTask, editTask, getClosed, getGraph, getLabels, getQueue, getSuggest, moveTask } from "./api.js";
import { setUpAddForm } from "./addform.js";
import { createBoard } from "./board.js";
import { createDetail } from "./detail.js";
import { createFilterBar, hashOf, isFiltered, matches, NO_FILTER, parseHash, withLabel } from "./filter.js";
import { createGraph } from "./graph.js";
import { closeMenusOutside } from "./menu.js";
import { ratioText, renderQueue } from "./queue.js";
import { reasonsById } from "./suggest.js";

const errorBar = document.getElementById("error");
// How many of the done tasks that match the filter the board shows, the largest ID first.
const BOARD_DONE_SHOWN = 20;
let view = "list";
let filter = NO_FILTER;
let labels = [];
let queue = { tasks: [], version: "none", taskVersions: {} };
let done = { tasks: [], total: 0, taskVersions: {} };
// The reasons of the suggestions by task ID (see reasonsById), read with the queue; null when they could not be read.
let reasons = null;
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

// The views and their buttons. The graph does not narrow by the filter: it hides the filter bar.
const VIEWS = { list: "view-list", board: "view-board", graph: "view-graph" };

// Returns the filter the view narrows by: none on the graph, which keeps the filter of the hash for the others.
const viewFilter = () => (view === "graph" ? NO_FILTER : filter);

// Returns the tasks of the queue that match the filter of the view.
const shownTasks = () => queue.tasks.filter((task) => matches(task, viewFilter()));

// Draws the filter bar, with the assignees of the queue to choose from.
function drawFilters() {
  const assignees = [...new Set(queue.tasks.map((task) => task.assignee))];
  filterBar.render(filter, { labels, assignees });
}

// Draws the list, the count, and the ratio (of the tasks that match the filter of the view) from the queue read last.
function drawQueue() {
  const { tasks, version } = queue;
  const shown = shownTasks();
  // The rows and the version they are moved with come from the same read.
  renderQueue(document.getElementById("queue"), shown, tasks, reasons ?? new Map(), {
    onOpen: openDetail,
    onMove: (id, before) => run(() => moveTask(id, version, before)),
    onLabel: filterByLabel,
  });
  const empty = document.getElementById("queue-empty");
  empty.hidden = shown.length > 0;
  empty.textContent = tasks.length === 0 ? "キューは空です" : "条件に合うタスクはありません";
  document.getElementById("count").textContent = isFiltered(viewFilter())
    ? `${shown.length} 件 / 全 ${tasks.length} 件`
    : `${tasks.length} 件`;
  document.getElementById("ratio").textContent = ratioText(shown);
  drawSuggestCount(shown, tasks);
  drawFilters();
}

// Draws how many tasks have suggestions (of those shown, and of the whole queue when filtered), or hides the count
// when the suggestions could not be read. Only the tasks of the queue count: a suggestion for a task the queue no
// longer has is left out.
function drawSuggestCount(shown, tasks) {
  const count = document.getElementById("suggest-count");
  count.hidden = reasons === null;
  if (reasons === null) return;
  const suggested = (list) => list.filter((task) => reasons.has(task.id)).length;
  count.textContent = isFiltered(viewFilter())
    ? `指摘 ${suggested(shown)} 件 / 全 ${suggested(tasks)} 件`
    : `指摘 ${suggested(tasks)} 件`;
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
    reasons: reasons ?? new Map(),
  });
}

// Reads the labels again, for the filter bar.
async function loadLabels() {
  labels = (await getLabels()).labels;
  drawFilters();
}

// Reads the suggestions; returns {reasons} (see reasonsById), or {error} when they could not be read.
function readSuggestions() {
  return getSuggest().then(
    (answer) => ({ reasons: reasonsById(answer) }),
    (error) => ({ error }),
  );
}

// Reads what the current view shows (the queue with its suggestions, on the board the done tasks that match the
// filter, and on the graph its tasks) and draws it. Only the latest read is kept: one started for an earlier view
// or filter, answered after a later one, is dropped, so the page never shows tasks of a filter it no longer has.
// When only the suggestions fail, the queue is drawn without them and their error is shown, unless the bar
// already shows another error (such as that of the write this read follows), which is kept.
async function loadView() {
  const mine = ++viewReads;
  const onBoard = view === "board";
  const onGraph = view === "graph";
  const [queueRead, doneRead, suggestRead, graphRead] = await Promise.all([
    getQueue(),
    onBoard ? getClosed({ ...filter, status: "done" }, 1) : null,
    readSuggestions(),
    onGraph ? getGraph() : null,
  ]);
  if (mine !== viewReads) return;
  queue = { tasks: queueRead.tasks, version: queueRead.version, taskVersions: queueRead.task_versions };
  reasons = suggestRead.reasons ?? null;
  if (suggestRead.error !== undefined && errorBar.hidden) showError(suggestRead.error.message);
  drawQueue();
  if (onGraph) graph.render(graphRead);
  if (!onBoard) return;
  done = {
    tasks: doneRead.tasks.slice(0, BOARD_DONE_SHOWN),
    total: doneRead.total,
    taskVersions: doneRead.task_versions,
  };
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
  if (action.kind === "done") return run(() => closeTask(id, version, "done", ""));
  return run(() => editTask(id, { version, status: action.status }));
}

// Shows the view and the filter the URL's hash names (the board for #kanban, the graph for #graph, the list
// otherwise) and reads it.
function showView() {
  ({ view, filter } = parseHash(location.hash));
  for (const [name, button] of Object.entries(VIEWS)) {
    document.getElementById(name).hidden = view !== name;
    document.getElementById(button).setAttribute("aria-pressed", String(view === name));
  }
  document.getElementById("filters").hidden = view === "graph";
  drawFilters();
  loadView().catch((error) => showError(error.message));
}

const detail = createDetail(run, showError);
const board = createBoard(document.getElementById("board"), {
  onOpen: openDetail,
  onDrop: writeDrop,
  onLabel: filterByLabel,
});
const graph = createGraph(document.getElementById("graph"), { onOpen: openDetail });
const filterBar = createFilterBar(document.getElementById("filters"), (next) => go({ filter: next }));
setUpAddForm(run);
closeMenusOutside();
for (const [name, button] of Object.entries(VIEWS)) {
  document.getElementById(button).addEventListener("click", () => go({ view: name }));
}
window.addEventListener("hashchange", showView);
showView();
loadLabels().catch((error) => showError(error.message));
