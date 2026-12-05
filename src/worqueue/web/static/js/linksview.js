// Draws the links view: the links of the buckets of the tasks that match the filter (Bucket related), then those of
// their labels (Label related), then those of the tasks themselves (Job related: the open tasks, then the closed ones
// of the page read), each section folding with whether it is open kept in localStorage. It only opens links; they are
// edited in the detail panel and the settings.

import { createPager } from "./closed.js";
import { isClosedFilter, isFiltered, matches, settingsHash, showsStatus } from "./filter.js";
import { labelChip, labelChips } from "./labels.js";
import { showLinks } from "./links.js";
import { isClosed, OPEN_STATUSES, statusMark } from "./status.js";

// The sections that fold, by the id of their `details`, with the key of localStorage that keeps whether each is
// open ("open") or folded ("collapsed").
const SECTIONS = {
  "links-buckets": "worqueue.links.buckets",
  "links-labels": "worqueue.links.labels",
  "links-jobs": "worqueue.links.jobs",
  "links-open": "worqueue.links.open",
  "links-closed": "worqueue.links.closed",
};

// Returns an element with a class and a text.
function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

// Opens or folds a section as localStorage keeps it (open when it keeps nothing or cannot be read), and keeps it
// there on each toggle, when it can be written.
function keepFolding(section, key) {
  try {
    section.open = localStorage.getItem(key) !== "collapsed";
  } catch {
    // Storage may be blocked; the section starts open then.
  }
  section.addEventListener("toggle", () => {
    try {
      localStorage.setItem(key, section.open ? "open" : "collapsed");
    } catch {
      // Storage may be blocked; the section still folds, only not across loads.
    }
  });
}

// Returns the labels (of GET /api/labels, in their order) that have links and that one of `tasks` has.
function labelsWithLinks(tasks, labels) {
  const names = new Set(tasks.flatMap((task) => task.labels));
  return labels.filter((label) => names.has(label.name) && label.links.length > 0);
}

// Returns the buckets (of GET /api/buckets, in their order) that have links and that one of `tasks` is in.
function bucketsWithLinks(tasks, buckets) {
  const names = new Set(tasks.map((task) => task.bucket));
  return buckets.filter((bucket) => names.has(bucket.name) && bucket.links.length > 0);
}

// Returns the line of the open tasks without a task to show: the queue empty, none that matches, or none of those
// with links.
function openEmptyText(queueTasks, matching) {
  if (queueTasks.length === 0) return "キューは空です";
  return matching.length === 0 ? "条件に合うタスクはありません" : "リンクのあるタスクはありません";
}

// Returns the line of the closed tasks without a task to show: none at all (with no condition but the status), none
// that matches, or none with links on the page read (on its only page, or on one of several).
function closedEmptyText(filter, closed) {
  const none = closed.counts.done + closed.counts.canceled === 0 && !isFiltered({ ...filter, status: null });
  if (none) return "閉じたタスクはありません";
  if (closed.total === 0) return "条件に合うタスクはありません";
  return closed.total <= closed.per_page ? "リンクのあるタスクはありません" : "このページにリンクのあるタスクはありません";
}

// Wires the view (`root`, the section #links) once and returns {render(read)}. `read` is what was read for one
// drawing: {filter, queue, closed, buckets, labels}: `filter` the one of the hash, `queue` the open tasks with their
// versions ({tasks, taskVersions}), `closed` one page of GET /api/closed with its versions ({tasks, total, counts, page,
// per_page, taskVersions}), `buckets` from GET /api/buckets, and `labels` from GET /api/labels. The handlers:
// onOpen(id) on a task's title, onBucket(name) on a bucket's name, onLabel(name) on a chip, onEditBucket(name) on
// このバケットを編集, onEditLabel(name) on このラベルを編集, onOpenTaskLink(id, version, index, action),
// onOpenBucketLink(name, index, action), and onOpenLabelLink(name, index, action) on a local link's 開く ("open") or
// フォルダを開く ("folder") (`version` the one of the task's file as drawn), onPage(page) on the pager of the closed
// tasks, and onMoreClosed() on the line of the closed tasks beyond the first page.
export function createLinksView(root, handlers) {
  const sections = Object.fromEntries(Object.keys(SECTIONS).map((id) => [id, root.querySelector(`#${id}`)]));
  for (const [id, key] of Object.entries(SECTIONS)) keepFolding(sections[id], key);
  const pager = createPager(sections["links-closed"].querySelector(".pager"), handlers.onPage);
  const more = sections["links-closed"].querySelector(".links-closed-more");
  more.addEventListener("click", () => handlers.onMoreClosed());

  // Fills a section with its items: its count in its summary, and its line `empty` when it has none.
  function fill(id, items, empty) {
    const section = sections[id];
    section.querySelector(":scope > summary .links-count").textContent = String(items.length);
    section.querySelector(":scope > .links-items").replaceChildren(...items);
    const line = section.querySelector(":scope > .links-empty");
    line.hidden = items.length > 0;
    line.textContent = empty;
  }

  // Returns one bucket with its name (which narrows to it), このバケットを編集, and its links.
  function bucketItem(bucket) {
    const article = element("article", "links-bucket");
    article.dataset.name = bucket.name;
    const head = element("div", "links-head");
    const name = element("button", "links-bucket-name", bucket.name);
    name.type = "button";
    name.addEventListener("click", () => handlers.onBucket(bucket.name));
    const edit = element("a", "links-bucket-edit", "このバケットを編集");
    edit.href = settingsHash({ kind: "bucket", name: bucket.name });
    edit.addEventListener("click", (event) => {
      event.preventDefault();
      handlers.onEditBucket(bucket.name);
    });
    head.append(name, edit);
    const list = element("ul", "links");
    showLinks(list, bucket.links, (index, action) => handlers.onOpenBucketLink(bucket.name, index, action));
    article.append(head, list);
    return article;
  }

  // Returns one label with its chip, このラベルを編集, and its links.
  function labelItem(label) {
    const article = element("article", "links-label");
    article.dataset.name = label.name;
    const head = element("div", "links-head");
    const edit = element("a", "links-label-edit", "このラベルを編集");
    edit.href = settingsHash({ kind: "label", name: label.name });
    edit.addEventListener("click", (event) => {
      event.preventDefault();
      handlers.onEditLabel(label.name);
    });
    head.append(labelChip(label.name, handlers.onLabel), edit);
    const list = element("ul", "links");
    showLinks(list, label.links, (index, action) => handlers.onOpenLabelLink(label.name, index, action));
    article.append(head, list);
    return article;
  }

  // Returns where a task stands: `#<position> · ID <id>` for an open one, `<mark> ID <id>` for a closed one.
  function placeOf(task) {
    const place = element("span", "links-place muted");
    if (!isClosed(task.status)) {
      place.textContent = `#${task.position} · ID ${task.id}`;
      return place;
    }
    place.append(element("span", `status status-${task.status}`, statusMark(task.status)), ` ID ${task.id}`);
    return place;
  }

  // Returns one task with where it stands, its title, its chips, and its links, opened with `version`.
  function taskItem(task, version) {
    const article = element("article", "links-task");
    article.dataset.id = String(task.id);
    const head = element("div", "links-head");
    const title = element("button", "links-task-title", task.title);
    title.type = "button";
    title.addEventListener("click", () => handlers.onOpen(task.id));
    head.append(placeOf(task), title, labelChips(task.labels, handlers.onLabel));
    const list = element("ul", "links");
    showLinks(list, task.links, (index, action) => handlers.onOpenTaskLink(task.id, version, index, action));
    article.append(head, list);
    return article;
  }

  // Returns the items of the tasks with links among `tasks`, each opened with its version in `versions`.
  function taskItems(tasks, versions) {
    return tasks.filter((task) => task.links.length > 0).map((task) => taskItem(task, versions[task.id] ?? "none"));
  }

  // Draws the closed tasks' pager when the filter is theirs, else the line of those beyond the page read.
  function drawClosedPages(filter, closed) {
    const paged = isClosedFilter(filter);
    if (paged) pager.render(closed);
    else sections["links-closed"].querySelector(".pager").hidden = true;
    const beyond = closed.total - closed.tasks.length;
    more.hidden = paged || beyond <= 0;
    more.textContent = `ほか ${beyond} 件の閉じたタスクは closed で絞ると見られます`;
  }

  function render({ filter, queue, closed, buckets, labels }) {
    // As the board shows its columns: both by default, only the open tasks for an open status, only the closed ones
    // for a closed status.
    const showsOpen = OPEN_STATUSES.some((status) => showsStatus(filter.status, status));
    const showsClosed = showsStatus(filter.status, "closed");
    const matching = showsOpen ? queue.tasks.filter((task) => matches(task, filter)) : [];
    const closedTasks = showsClosed ? closed.tasks : [];
    const shown = [...matching, ...closedTasks];
    fill("links-buckets", bucketsWithLinks(shown, buckets).map(bucketItem), "リンクのあるバケットはありません");
    fill("links-labels", labelsWithLinks(shown, labels).map(labelItem), "リンクのあるラベルはありません");
    sections["links-open"].hidden = !showsOpen;
    fill("links-open", taskItems(matching, queue.taskVersions), openEmptyText(queue.tasks, matching));
    sections["links-closed"].hidden = !showsClosed;
    fill("links-closed", taskItems(closedTasks, closed.taskVersions), closedEmptyText(filter, closed));
    drawClosedPages(filter, closed);
  }

  return { render };
}
