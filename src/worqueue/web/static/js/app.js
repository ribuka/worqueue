// Wires the page together: switches between the views (the settings among them) and the filter in the URL's hash,
// loads them with the sidebar, and runs each write with its error shown and the page refreshed.
// When the view changes (by any way: its button, ⚙, a link, the browser's back), the detail panel closes, after
// asking when something typed there would be lost; 編集に戻る keeps the view and its URL.

import {
  closeTask,
  editTask,
  getClosed,
  getClosedGroups,
  getGraph,
  getLabels,
  getQueue,
  getSuggest,
  moveTask,
  openLabelLink,
  openLink as openTaskLink,
} from "./api.js";
import { scrollWhileDragging } from "./autoscroll.js";
import { createBoard } from "./board.js";
import { createClosedList } from "./closed.js";
import { createDetail } from "./detail.js";
import {
  bucketsOf,
  createFilterBar,
  drawLabelLinks,
  hashOf,
  isClosedFilter,
  isFiltered,
  matches,
  NO_BUCKET,
  NO_FILTER,
  parseHash,
  settingsHash,
  toggleAssignee,
  toggleBucket,
  toggleLabel,
  withConditions,
  withLabel,
} from "./filter.js";
import { createGraph } from "./graph.js";
import { withLabelColors } from "./labels.js";
import { createLinksView } from "./linksview.js";
import { closeMenusOutside } from "./menu.js";
import { renderQueue } from "./queue.js";
import { watchServerStatus } from "./serverstatus.js";
import { createSettings } from "./settings.js";
import { createSidebar } from "./sidebar.js";
import { OPEN_STATUSES } from "./status.js";
import { reasonsById } from "./suggest.js";

const errorBar = document.getElementById("error");
// How many of the closed tasks that match the filter the board shows, the largest ID first.
const BOARD_CLOSED_SHOWN = 20;
let view = "list";
let filter = NO_FILTER;
// The label whose editor the settings have open (see parseHash).
let edit = null;
// The labels read last (see getLabels) and the version of labels.yml they were read at.
let labels = [];
let labelsVersion = "none";
let queue = { tasks: [], version: "none", taskVersions: {} };
// The page of the closed tasks read last (see getClosed), with its versions as taskVersions.
let closed = { tasks: [], total: 0, counts: { done: 0, canceled: 0 }, page: 1, per_page: 1, taskVersions: {} };
// The closed tasks of the board's value columns or lanes read last (see getClosedGroups), with their versions as
// taskVersions; no groups when they were not read.
const NO_GROUPS = { groups: [], taskVersions: {} };
let closedGroups = NO_GROUPS;
// The reasons of the suggestions by task ID (see reasonsById), read with the queue; null when they could not be read.
let reasons = null;
// Counts the reads of the view: only the latest one is drawn (see loadView).
let viewReads = 0;
// Counts the reads of the labels: only the latest one is kept (see loadLabels).
let labelReads = 0;
// The URL of the view shown last (see showView), which 編集に戻る puts back after the hash changed (see leaveView).
let shownUrl = location.href;
// Whether the panel is asking before the view changes (see leaveView).
let asking = false;

// Shows a message in the error bar, or hides the bar for null.
function showError(message) {
  errorBar.textContent = message ?? "";
  errorBar.hidden = message === null;
}

// The gap between the top bar's bottom and the detail panel's top once the page is scrolled, in CSS pixels.
const DETAIL_GAP = 12;

// Keeps --detail-top at where the fixed detail panel starts: the layout's top, so that it covers none of the
// filter bar, the label links and the error bar above it, until the page scrolls them under the top bar, and then
// DETAIL_GAP below the top bar. Keeps --bar-height at the top bar's height, under which the sidebar stays. Both are
// measured again on a scroll and on any change of the body's size (the top bar or the filter bar wrapping, the error
// bar shown or hidden, the window resized).
function followDetailTop() {
  const bar = document.querySelector("header.bar");
  const layout = document.querySelector("main.layout");
  const write = () => {
    const top = Math.max(bar.getBoundingClientRect().bottom + DETAIL_GAP, layout.getBoundingClientRect().top);
    document.documentElement.style.setProperty("--detail-top", `${top}px`);
    document.documentElement.style.setProperty("--bar-height", `${bar.offsetHeight}px`);
  };
  window.addEventListener("scroll", write, { passive: true });
  new ResizeObserver(write).observe(document.body);
  write();
}

// Shows the view and the filter of a hash, keeping the other when one is not given.
function go({ view: nextView = view, filter: nextFilter = filter }) {
  location.hash = hashOf(nextView, nextFilter);
}

// Adds a label to the filter (on a click of a chip).
function filterByLabel(name) {
  go({ filter: withLabel(filter, name) });
}

// The views and their buttons. The graph does not narrow by the filter: it hides the filter bar. The settings
// (opened from the top bar's ⚙, without a button among these) hide the filter bar and the top bar's 追加.
const VIEWS = { list: "view-list", board: "view-board", graph: "view-graph", links: "view-links" };

// Returns whether the view narrows by the filter (the list, the board, and the links).
const filtersView = () => view === "list" || view === "board" || view === "links";

// Returns the filter the view narrows by: none on the graph and the settings, which keeps the filter of the hash
// for the others.
const viewFilter = () => (filtersView() ? filter : NO_FILTER);

// Returns the tasks of the queue that match the filter of the view.
const shownTasks = () => queue.tasks.filter((task) => matches(task, viewFilter()));

// Returns whether the view shows the closed tasks of the hash's page (the filter's status is one of theirs): the list
// instead of the queue, the links only theirs.
const pagesClosed = () => (view === "list" || view === "links") && isClosedFilter(filter);

// Returns how many tasks of each status match the filter but its status: the open ones counted in the queue, the
// closed ones as GET /api/closed counted them.
function statusCounts() {
  const others = { ...filter, status: null };
  const counts = { ...closed.counts };
  for (const status of OPEN_STATUSES) {
    counts[status] = queue.tasks.filter((task) => task.status === status && matches(task, others)).length;
  }
  return counts;
}

// Draws the filter bar, with the buckets and the assignees of the queue to choose from, and the links of its label
// below it (not on the links, whose Label related has them).
function drawFilters() {
  const assignees = [...new Set(queue.tasks.map((task) => task.assignee))];
  filterBar.render(filter, { labels, buckets: bucketsOf(queue.tasks), assignees, counts: statusCounts() });
  drawLabelLinks(document.getElementById("label-links"), view === "links" ? NO_FILTER : viewFilter(), labels, openLink);
}

// Opens a local link of a task with the version of its file as drawn; nothing is written, so the page is not read
// again.
function openTaskLinkOf(id, version, index, action) {
  openTaskLink(id, version, index, action).then(
    () => showError(null),
    (error) => showError(error.message),
  );
}

// Opens a local link of a label (in labels.yml as read last); nothing is written, so the page is not read again.
function openLink(name, index, action) {
  openLabelLink(name, labelsVersion, index, action).then(
    () => showError(null),
    (error) => showError(error.message),
  );
}

// Draws the list (the queue, or the closed tasks read last when the filter's status is one of theirs) with the top
// bar, and the filter bar.
function drawList() {
  if (pagesClosed()) drawClosed();
  else drawQueue();
  drawFilters();
}

// Draws the list and the count (of the tasks that match the filter of the view) from the queue read last.
function drawQueue() {
  const { tasks, version } = queue;
  const shown = shownTasks();
  // The rows and the version they are moved with come from the same read.
  renderQueue(document.getElementById("queue"), shown, tasks, reasons ?? new Map(), {
    onOpen: openDetail,
    onBase: openDraft,
    onMove: (id, before) => run(() => moveTask(id, version, before)),
    onLabel: filterByLabel,
  });
  document.getElementById("closed-pager").hidden = true;
  const empty = document.getElementById("queue-empty");
  empty.hidden = shown.length > 0;
  empty.textContent = tasks.length === 0 ? "キューは空です" : "条件に合うタスクはありません";
  document.getElementById("count").textContent = isFiltered(viewFilter())
    ? `${shown.length} 件 / 全 ${tasks.length} 件`
    : `${tasks.length} 件`;
}

// Draws the list of the page of closed tasks read last, with its count on the top bar.
function drawClosed() {
  closedList.render(closed);
  const empty = document.getElementById("queue-empty");
  empty.hidden = closed.tasks.length > 0;
  const none = closed.counts.done + closed.counts.canceled === 0 && !isFiltered({ ...filter, status: null });
  empty.textContent = none ? "閉じたタスクはありません" : "条件に合うタスクはありません";
  document.getElementById("count").textContent = `closed ${closed.total} 件`;
}

// Draws the sidebar from the queue, its suggestions, and the labels read last, with the conditions of the hash pressed.
function drawSidebar() {
  sidebar.render({ tasks: queue.tasks, reasons, labels, filter });
}

// Opens a suggested task of the sidebar in the detail panel, scrolling to its row or card when the view shows it.
// The settings, where the panel is always closed, leave for the list first (shown at once, so that the hashchange
// that follows finds the list and keeps the panel open).
function openSuggested(id) {
  if (view === "settings") {
    leaveView(() => {
      location.hash = hashOf("list", NO_FILTER);
      showView();
      openDetail(id);
    });
    return;
  }
  // The row or card of the task, when the view draws the open tasks (none on the graph and the closed tasks' list).
  const selector = {
    list: pagesClosed() ? null : `#queue > li[data-id="${id}"]`,
    board: `.card[data-id="${id}"]`,
  }[view];
  if (selector) document.querySelector(selector)?.scrollIntoView({ block: "center" });
  openDetail(id);
}

// Runs a press of a bucket, an assignee, or a label of the sidebar: the list and the board take the filter `change`
// makes of theirs; the graph and the settings, which do not narrow, go to the list with it (from the hash's filter).
function pressCondition(change) {
  if (filtersView()) go({ filter: change(filter) });
  else pressView("list", () => hashOf("list", change(filter)));
}

// Draws the links from the queue, the closed tasks, and the labels read last, when the view shows them.
function drawLinks() {
  if (view === "links") linksView.render({ filter, queue, closed, labels });
}

// Draws the board with the columns of `columns` and the rows of `rows` (the kinds they were read for) from the queue,
// the closed tasks, and the closed tasks of the value columns or the lanes read last. The value null of the groups (no
// bucket) is NO_BUCKET there.
function drawBoard(columns, rows) {
  const groups = closedGroups.groups.map((group) => [
    group.value ?? NO_BUCKET,
    { total: group.total, tasks: group.tasks.slice(0, BOARD_CLOSED_SHOWN) },
  ]);
  board.render({
    columns,
    rows,
    tasks: queue.tasks,
    shown: shownTasks(),
    filter,
    closed: closed.tasks.slice(0, BOARD_CLOSED_SHOWN),
    closedTotal: closed.total,
    groups: new Map(groups),
    queueVersion: queue.version,
    taskVersions: { ...closed.taskVersions, ...closedGroups.taskVersions, ...queue.taskVersions },
    reasons: reasons ?? new Map(),
  });
}

// Returns the field ("bucket" or "assignee") whose closed tasks by value the board of the columns `columns` and the rows
// `rows` shows (those of its value columns, else those of its lanes), or null for none: none by status without rows,
// and none when the filter's status is an open one.
function groupedField(columns, rows) {
  if (OPEN_STATUSES.includes(filter.status)) return null;
  if (columns !== "status") return columns;
  return rows === "none" ? null : rows;
}

// Reads the labels again, for the filter bar, the links of its label, and the colors of the chips (those drawn before
// the labels were read, such as by a read of the view answered first, are painted again). Only the latest read is
// kept.
async function loadLabels() {
  const mine = ++labelReads;
  const answer = await withLabelColors(getLabels());
  if (mine !== labelReads) return;
  ({ labels, version: labelsVersion } = answer);
  drawFilters();
  drawSidebar();
  drawLinks();
}

// Reads the suggestions; returns {reasons} (see reasonsById), or {error} when they could not be read.
function readSuggestions() {
  return getSuggest().then(
    (answer) => ({ reasons: reasonsById(answer) }),
    (error) => ({ error }),
  );
}

// Reads what the current view shows (the queue with its suggestions; on the list, the board, and the links the closed
// tasks that match the filter, of the filter's page when the list or the links show them by pages and of the first
// page otherwise; on the board by a bucket or an assignee, or with lanes, the closed tasks of each value (see
// groupedField); and on the graph its tasks) and draws it. Only the latest read is kept: one started for an earlier
// view or filter, answered after a later one, is dropped, so the page never shows tasks of a filter it no longer has.
// When only the suggestions fail, the queue is drawn without them and their error is shown, unless the bar
// already shows another error (such as that of the write this read follows), which is kept.
async function loadView() {
  const mine = ++viewReads;
  const onGraph = view === "graph";
  // The kinds of the board's columns and rows this read is for: a later choice reads again.
  const columns = board.columns();
  const rows = board.rows();
  const grouped = view === "board" ? groupedField(columns, rows) : null;
  const [queueRead, closedRead, suggestRead, graphRead, groupsRead] = await Promise.all([
    getQueue(),
    filtersView() ? getClosed(filter, pagesClosed() ? (filter.page ?? 1) : 1) : null,
    readSuggestions(),
    onGraph ? getGraph() : null,
    grouped === null ? null : getClosedGroups(grouped, filter),
  ]);
  if (mine !== viewReads) return;
  queue = { tasks: queueRead.tasks, version: queueRead.version, taskVersions: queueRead.task_versions };
  if (closedRead !== null) closed = { ...closedRead, taskVersions: closedRead.task_versions };
  closedGroups = groupsRead === null ? NO_GROUPS : { groups: groupsRead.groups, taskVersions: groupsRead.task_versions };
  reasons = suggestRead.reasons ?? null;
  if (suggestRead.error !== undefined && errorBar.hidden) showError(suggestRead.error.message);
  drawList();
  drawSidebar();
  if (onGraph) graph.render(graphRead);
  if (view === "board") drawBoard(columns, rows);
  drawLinks();
}

// Reads the current view (and the settings when they are shown) and the labels again, and the open task by
// `reloadDetail`.
async function refresh(reloadDetail) {
  await Promise.all([loadView(), loadLabels(), reloadDetail(), view === "settings" ? settings.reload() : null]);
}

// Runs a write; on success hides the error and refreshes, on failure shows it (and refreshes after a 409).
// `reloadDetail` reads the detail panel in the refresh: by default not while it has something typed and unsaved, so
// that a write from outside the panel does not lose it; the panel's own writes give theirs.
async function run(action, reloadDetail = detail.reloadUnlessUnsaved) {
  try {
    await action();
    showError(null);
    await refresh(reloadDetail);
  } catch (error) {
    showError(error.message);
    if (error.status === 409) await refresh(reloadDetail).catch(() => {});
  }
}

// Opens a task in the detail panel, after asking when something typed there and unsaved would be lost.
function openDetail(id) {
  detail.open(id).catch((error) => showError(error.message));
}

// Opens, in the detail panel, the draft of a new task made from a task (on このタスクをもとに作る of its ⋯ menu), after
// asking as openDetail does.
function openDraft(id) {
  detail.openDraft(id).catch((error) => showError(error.message));
}

// Runs the write of a drop on the board, with the versions of the board as drawn (`drawn`): never those of a
// later read, which could match a file changed after the cards were drawn. A task without a version is sent
// as "none", which the server refuses.
function writeDrop(id, action, drawn) {
  if (action.kind === "move") return run(() => moveTask(id, drawn.queueVersion, action.before));
  const version = drawn.taskVersions[id] ?? "none";
  if (action.kind === "done") return run(() => closeTask(id, version, "done", ""));
  if (action.kind === "field") return run(() => editTask(id, { version, [action.field]: action.value }));
  return run(() => editTask(id, { version, status: action.status }));
}

// Shows the view and the filter the URL's hash names (the board for #kanban, the graph for #graph, the links for
// #links, the settings for #settings, the list otherwise) and reads it; the settings read their labels each time.
function showView() {
  ({ view, filter, edit } = parseHash(location.hash));
  for (const [name, button] of Object.entries(VIEWS)) {
    document.getElementById(name).hidden = view !== name;
    document.getElementById(button).setAttribute("aria-pressed", String(view === name));
  }
  document.getElementById("settings").hidden = view !== "settings";
  document.querySelector("main.layout").dataset.view = view;
  // The graph hides the filter bar by CSS, keeping its place for #detail-expand; the settings hide the whole row (the
  // detail panel is always closed there).
  const toolbar = document.getElementById("toolbar");
  toolbar.dataset.view = view;
  toolbar.hidden = view === "settings";
  document.getElementById("add-button").hidden = view === "settings";
  drawFilters();
  drawSidebar();
  drawLinks();
  loadView().catch((error) => showError(error.message));
  if (view === "settings") settings.show(edit).catch((error) => showError(error.message));
  shownUrl = location.href;
}

// Leaves the view shown for another: closes the detail panel after asking (see closeAfterAsking), then calls
// `then()`. On 編集に戻る the view stays, and its URL is put back if the hash has changed (replaceState fires no
// hashchange). Does nothing while already asking: the answer decides by the hash then (the URL put back, or the view
// it names shown by `then`).
async function leaveView(then) {
  if (asking) return;
  asking = true;
  const left = await detail.closeAfterAsking();
  asking = false;
  if (left) then();
  else if (location.href !== shownUrl) history.replaceState(history.state, "", shownUrl);
}

// Moves to the view `name` by its button (or ⚙), to the hash `toHash()` gives: at once for the view shown (the panel
// stays open), else after leaving the view, before the hash changes (so 編集に戻る adds nothing to the history).
function pressView(name, toHash) {
  if (name === view) {
    location.hash = toHash();
    return;
  }
  leaveView(() => {
    const before = location.href;
    location.hash = toHash();
    // No hashchange comes when the hash already names it (moved there by the browser while asking).
    if (location.href === before) showView();
  });
}

// Shows the hash: at once when it names the view shown (a change of the filter keeps the panel open), else after
// leaving the view. Does nothing while asking: the answer decides (see leaveView).
function onHashChange() {
  if (asking) return;
  if (parseHash(location.hash).view === view) showView();
  else leaveView(showView);
}

const detail = createDetail(run, showError);
const board = createBoard(document.getElementById("board"), {
  onOpen: openDetail,
  onBase: openDraft,
  onDrop: writeDrop,
  onLabel: filterByLabel,
  onChoice: () => loadView().catch((error) => showError(error.message)),
});
const closedList = createClosedList(document.getElementById("queue"), document.getElementById("closed-pager"), {
  onOpen: openDetail,
  onBase: openDraft,
  onLabel: filterByLabel,
  onPage: (page) => go({ filter: { ...filter, page: page > 1 ? page : null } }),
});
const graph = createGraph(document.getElementById("graph"), { onOpen: openDetail });
const linksView = createLinksView(document.getElementById("links"), {
  onOpen: openDetail,
  onLabel: filterByLabel,
  onEditLabel: (name) => pressView("settings", () => settingsHash(name)),
  onOpenTaskLink: openTaskLinkOf,
  onOpenLabelLink: openLink,
  onPage: (page) => go({ filter: { ...filter, page: page > 1 ? page : null } }),
  onMoreClosed: () => go({ filter: withConditions(filter, { status: "closed" }) }),
});
const filterBar = createFilterBar(document.getElementById("filters"), (next) => go({ filter: next }));
const settings = createSettings(document.getElementById("settings"), { run, showError });
const sidebar = createSidebar(document.getElementById("sidebar"), {
  onTask: openSuggested,
  onBucket: (name) => pressCondition((current) => toggleBucket(current, name)),
  onAssignee: (name) => pressCondition((current) => toggleAssignee(current, name)),
  onLabel: (name) => pressCondition((current) => toggleLabel(current, name)),
  onEditLabel: (name) => pressView("settings", () => settingsHash(name)),
});
document.getElementById("add-button").addEventListener("click", () =>
  detail.openNew().catch((error) => showError(error.message)),
);
document.getElementById("detail-expand").addEventListener("click", () => detail.expand());
closeMenusOutside();
scrollWhileDragging();
followDetailTop();
for (const [name, button] of Object.entries(VIEWS)) {
  document.getElementById(button).addEventListener("click", () => pressView(name, () => hashOf(name, filter)));
}
document.getElementById("settings-button").addEventListener("click", () =>
  pressView("settings", () => settingsHash(null)),
);
window.addEventListener("hashchange", onHashChange);
showView();
loadLabels().catch((error) => showError(error.message));
watchServerStatus(document.getElementById("sidebar-footer"));
