// Draws the sidebar at the left of the page: where to look in the whole queue (its suggestions by reason, its
// buckets, its assignees, its labels, and its ratio of manage to implement work), and its folding, kept in
// localStorage.
// It counts the whole queue whatever the filter; what a press does is left to the handlers app.js gives.

import { bucketsOf, inBucket } from "./filter.js";
import { labelChip } from "./labels.js";
import { ratioCounts, ratioText } from "./queue.js";
import { reasonText } from "./suggest.js";
import { lineIcon } from "./svg.js";

// The key of localStorage that keeps whether the sidebar is open ("open") or folded ("collapsed").
const STORAGE_KEY = "worqueue.sidebar";
// Below this width of the window, the sidebar starts folded when localStorage keeps nothing.
const NARROW_WIDTH = 1200;
// The headings of the groups of suggestions, in their order: the words of the table of the reorder conditions.
const REASON_HEADINGS = new Map([
  ["due_soon", "期限が近いのに下"],
  ["unblocked", "着手できるようになった"],
  ["stale", "振ったまま更新がない"],
  ["blocking", "他が待っている"],
]);
// The assignee of my own tasks, and how the sidebar names it.
const ME = "me";
const ME_TEXT = "自分";
// The icons: « folds the sidebar, » opens it again (those of #detail-expand and #detail-collapse), the pencil edits.
const FOLD_ICON = ["M12 4 8 8l4 4M7.5 4l-4 4 4 4"];
const OPEN_ICON = ["M4 4l4 4-4 4M8.5 4l4 4-4 4"];
const PENCIL_ICON = ["M11 2.5 13.5 5 5.5 13H3v-2.5z", "M9.5 4 12 6.5"];

// Returns whether the sidebar starts folded: as localStorage keeps it, else when the window is narrow.
function startsFolded() {
  let kept = null;
  try {
    kept = localStorage.getItem(STORAGE_KEY);
  } catch {
    // Storage may be blocked; the width decides then.
  }
  if (kept === "open" || kept === "collapsed") return kept === "collapsed";
  return window.innerWidth < NARROW_WIDTH;
}

// Keeps whether the sidebar is folded in localStorage, when it can be written.
function keepFolded(folded) {
  try {
    localStorage.setItem(STORAGE_KEY, folded ? "collapsed" : "open");
  } catch {
    // Storage may be blocked; the sidebar still folds, only not across loads.
  }
}

// Returns an element with a class and a text.
function element(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

// Returns the muted line shown in a section with nothing to list.
function emptyLine(text) {
  return element("p", "sidebar-empty muted", text);
}

// Writes the summary of a section: its title and, unless null, its count.
function writeSummary(section, title, count) {
  const summary = section.querySelector("summary");
  summary.replaceChildren(element("span", "sidebar-title", title));
  if (count !== null) summary.append(" ", element("span", "sidebar-count", String(count)));
}

// Returns the tasks of the queue with suggestions, each with its reasons, grouped by the kind of reason: the known
// kinds in the order of REASON_HEADINGS, then the others in the order they appear; a task with two reasons is in
// both groups. Each group is {kind, heading, items: [{task, reason}]} and none is empty.
function groupSuggestions(tasks, reasons) {
  const groups = new Map([...REASON_HEADINGS].map(([kind, heading]) => [kind, { kind, heading, items: [] }]));
  for (const task of tasks) {
    for (const reason of reasons.get(task.id) ?? []) {
      if (!groups.has(reason.kind)) groups.set(reason.kind, { kind: reason.kind, heading: reason.kind, items: [] });
      groups.get(reason.kind).items.push({ task, reason });
    }
  }
  return [...groups.values()].filter((group) => group.items.length > 0);
}

// Returns the assignees of the tasks: me first, then the others in the order of sort() (that of the filter bar).
function assigneesOf(tasks) {
  const names = [...new Set(tasks.map((task) => task.assignee))].sort();
  return names.includes(ME) ? [ME, ...names.filter((name) => name !== ME)] : names;
}

// Returns the row of one value of a condition (a bucket or an assignee): a button `data-<key>="<value>"`, pressed
// when `pressed`, showing `text` and, on its right, how many of `tasks` (those with the value) there are, how many are
// doing, and how many have suggestions (not when `reasons` is null). `onPress(value)` runs on a click.
function conditionRow({ key, value, text, tasks, reasons, pressed, onPress }) {
  const stats = [String(tasks.length), `doing ${tasks.filter((task) => task.status === "doing").length}`];
  if (reasons !== null) stats.push(`指摘 ${tasks.filter((task) => reasons.has(task.id)).length}`);
  const button = element("button", "sidebar-row");
  button.type = "button";
  button.dataset[key] = value;
  button.setAttribute("aria-pressed", String(pressed));
  button.append(element("span", "sidebar-name", text));
  button.append(element("span", "sidebar-stats muted", stats.join(" · ")));
  button.addEventListener("click", () => onPress(value));
  return button;
}

// Wires the sidebar inside `root` once and returns {render({tasks, reasons, labels, filter})}: `tasks` the queue,
// `reasons` the suggestions by ID (null when they could not be read), `labels` from GET /api/labels, `filter` the one
// of the hash, whose bucket, assignee, and labels are shown pressed. The handlers run on a press: onTask(id) on a
// suggested task, onBucket(name), onAssignee(name), and onLabel(name) on a bucket (NO_BUCKET for the tasks without
// one), an assignee, or a label, onEditLabel(name) on a label's pencil or its right click.
export function createSidebar(root, { onTask, onBucket, onAssignee, onLabel, onEditLabel }) {
  const toggle = root.querySelector("#sidebar-toggle");
  const badge = root.querySelector("#sidebar-badge");
  const sections = {
    suggest: root.querySelector("#sidebar-suggest"),
    bucket: root.querySelector("#sidebar-bucket"),
    assignee: root.querySelector("#sidebar-assignee"),
    label: root.querySelector("#sidebar-label"),
    ratio: root.querySelector("#sidebar-ratio"),
  };
  // The kinds of the groups of suggestions folded by hand: they stay folded when the groups are drawn again.
  const foldedGroups = new Set();

  function fold(folded) {
    root.toggleAttribute("data-collapsed", folded);
    const text = folded ? "サイドバーを開く" : "サイドバーを畳む";
    toggle.setAttribute("aria-label", text);
    toggle.title = text;
    toggle.setAttribute("aria-expanded", String(!folded));
    toggle.replaceChildren(lineIcon(folded ? OPEN_ICON : FOLD_ICON));
  }
  toggle.addEventListener("click", () => {
    const folded = !root.hasAttribute("data-collapsed");
    fold(folded);
    keepFolded(folded);
  });
  fold(startsFolded());

  function suggestedTask({ task, reason }) {
    const button = element("button", "sidebar-task", `#${task.id} ${task.title}`);
    button.type = "button";
    button.dataset.id = String(task.id);
    button.title = reasonText(reason, task.due);
    button.addEventListener("click", () => onTask(task.id));
    return button;
  }

  function suggestionGroup(group) {
    const details = element("details", "sidebar-group");
    details.dataset.kind = group.kind;
    details.open = !foldedGroups.has(group.kind);
    const summary = document.createElement("summary");
    summary.append(element("span", "sidebar-title", group.heading), " ");
    summary.append(element("span", "sidebar-count", String(group.items.length)));
    details.append(summary, ...group.items.map(suggestedTask));
    details.addEventListener("toggle", () => {
      if (details.open) foldedGroups.delete(group.kind);
      else foldedGroups.add(group.kind);
    });
    return details;
  }

  function drawSuggestions(tasks, reasons) {
    const body = sections.suggest.querySelector(".sidebar-body");
    if (reasons === null) {
      writeSummary(sections.suggest, "指摘", null);
      body.replaceChildren(emptyLine("指摘を読み込めませんでした"));
      return;
    }
    const suggested = tasks.filter((task) => reasons.has(task.id)).length;
    writeSummary(sections.suggest, "指摘", suggested);
    const groups = groupSuggestions(tasks, reasons);
    body.replaceChildren(...(groups.length === 0 ? [emptyLine("指摘はありません")] : groups.map(suggestionGroup)));
  }

  function drawBuckets(tasks, reasons, filter) {
    const body = sections.bucket.querySelector(".sidebar-body");
    const rows = bucketsOf(tasks).map((name) =>
      conditionRow({
        key: "bucket",
        value: name,
        text: name,
        tasks: tasks.filter((task) => inBucket(task, name)),
        reasons,
        pressed: filter.bucket === name,
        onPress: onBucket,
      }),
    );
    body.replaceChildren(...(rows.length === 0 ? [emptyLine("タスクはありません")] : rows));
  }

  function drawAssignees(tasks, reasons, filter) {
    const body = sections.assignee.querySelector(".sidebar-body");
    const rows = assigneesOf(tasks).map((name) =>
      conditionRow({
        key: "assignee",
        value: name,
        text: name === ME ? ME_TEXT : name,
        tasks: tasks.filter((task) => task.assignee === name),
        reasons,
        pressed: filter.assignee === name,
        onPress: onAssignee,
      }),
    );
    body.replaceChildren(...(rows.length === 0 ? [emptyLine("タスクはありません")] : rows));
  }

  function labelRow(name, tasks, filter) {
    const row = element("div", "sidebar-label");
    row.dataset.name = name;
    const pick = element("button", "sidebar-label-filter");
    pick.type = "button";
    pick.setAttribute("aria-pressed", String(filter.labels.includes(name)));
    const count = tasks.filter((task) => task.labels.includes(name)).length;
    pick.append(labelChip(name), element("span", "sidebar-stats muted", String(count)));
    pick.addEventListener("click", () => onLabel(name));
    const edit = element("button", "icon-button sidebar-label-edit");
    edit.type = "button";
    edit.setAttribute("aria-label", `「${name}」を編集`);
    edit.title = "ラベルを編集";
    edit.append(lineIcon(PENCIL_ICON));
    edit.addEventListener("click", () => onEditLabel(name));
    row.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      onEditLabel(name);
    });
    row.append(pick, edit);
    return row;
  }

  function drawLabels(tasks, labels, filter) {
    const body = sections.label.querySelector(".sidebar-body");
    const rows = labels.map((label) => labelRow(label.name, tasks, filter));
    body.replaceChildren(...(rows.length === 0 ? [emptyLine("ラベルはありません")] : rows));
  }

  function drawRatio(tasks) {
    const body = sections.ratio.querySelector(".sidebar-body");
    const { manage, implement } = ratioCounts(tasks);
    body.replaceChildren(element("div", "sidebar-ratio-text", ratioText(tasks)));
    if (manage + implement === 0) return;
    const bar = element("div", "sidebar-ratio-bar");
    for (const [kind, count] of [["manage", manage], ["implement", implement]]) {
      const part = element("div", `sidebar-ratio-${kind}`);
      part.style.width = `${(count / (manage + implement)) * 100}%`;
      bar.append(part);
    }
    body.append(bar);
  }

  function render({ tasks, reasons, labels, filter }) {
    drawSuggestions(tasks, reasons);
    drawBuckets(tasks, reasons, filter);
    drawAssignees(tasks, reasons, filter);
    drawLabels(tasks, labels, filter);
    drawRatio(tasks);
    const suggested = reasons === null ? 0 : tasks.filter((task) => reasons.has(task.id)).length;
    badge.hidden = suggested === 0;
    badge.textContent = String(suggested);
    badge.title = `指摘 ${suggested} 件`;
  }

  return { render };
}
