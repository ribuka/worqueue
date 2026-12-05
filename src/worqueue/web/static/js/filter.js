// Keeps the filter of the list, the board, and the links: reads and writes it with the view in the URL's hash
// (`#<view>?<query>`), tells which tasks match it, and draws the filter bar with the links of its bucket and its label.
// The graph keeps the filter in its hash without narrowing by it; the settings keep no filter, only the editor (of a
// label or a bucket) open. The
// notes keep a filter of their own (the notes' filter) and the note open, in the hash as the others keep theirs.

import { createLabelPicker, labelChip } from "./labels.js";
import { inlineLinks } from "./links.js";
import { kindLabel } from "./queue.js";
import { CLOSED_STATUSES, OPEN_STATUSES, statusText } from "./status.js";

// The view of each name in the hash other than the list's (the list for any other name).
const HASH_VIEWS = { kanban: "board", graph: "graph", links: "links", notes: "notes", settings: "settings" };
const KINDS = ["manage", "implement"];
// The filter's status for all the closed tasks (null is all the open ones).
const CLOSED = "closed";
const STATUSES = [CLOSED, ...OPEN_STATUSES, ...CLOSED_STATUSES];
// The keys of the conditions other than `label`, in their order in the hash.
const CONDITION_KEYS = ["bucket", "assignee", "kind", "status", "q"];
// The keys of the hash's query other than `label`, in their order.
const HASH_KEYS = [...CONDITION_KEYS, "page"];

// The filter: labels a task must all have, and the bucket, assignee, kind, status, and title text (null for any; the
// bucket NO_BUCKET for the tasks without one; the status null for the open tasks, "closed" for the closed ones), and
// the page of the closed tasks the list shows (null for the first). The page is not a condition: changing a condition
// goes back to the first page.
export const NO_FILTER = Object.freeze({
  labels: [],
  bucket: null,
  assignee: null,
  kind: null,
  status: null,
  q: null,
  page: null,
});

// The bucket of the filter, and how the page names it, for the tasks without a bucket.
export const NO_BUCKET = "None";

// Returns whether a task is in the bucket `name` (NO_BUCKET: it has none).
export function inBucket(task, name) {
  return name === NO_BUCKET ? task.bucket === null : task.bucket === name;
}

// Returns the buckets of the tasks to choose from: their names in the order of sort(), then NO_BUCKET when one of
// them has none.
export function bucketsOf(tasks) {
  const names = [...new Set(tasks.map((task) => task.bucket).filter((name) => name !== null))].sort();
  return tasks.some((task) => task.bucket === null) ? [...names, NO_BUCKET] : names;
}

// The assignee of my own tasks, and how the page names it.
const ME = "me";
const ME_TEXT = "自分";

// Returns the assignees of the tasks: me first, then the others in the order of sort() (that of the filter bar).
export function assigneesOf(tasks) {
  const names = [...new Set(tasks.map((task) => task.assignee))].sort();
  return names.includes(ME) ? [ME, ...names.filter((name) => name !== ME)] : names;
}

// Returns how the page names an assignee: 自分 for me, a member by their name.
export function assigneeText(name) {
  return name === ME ? ME_TEXT : name;
}

// Returns a value trimmed, or null when it is missing or blank (the server refuses a blank one).
function filled(value) {
  const text = (value ?? "").trim();
  return text === "" ? null : text;
}

// Returns whether the filter's status is one of the closed tasks' ("closed", "done", or "canceled").
export function isClosedFilter(filter) {
  return filter.status === CLOSED || CLOSED_STATUSES.includes(filter.status);
}

// Returns whether a view of the whole flow (the board, the links) shows the tasks of `status` (an open status, or
// "closed" for all the closed tasks) for the filter's status `filterStatus`: every status for null (the open tasks:
// such a view shows the whole flow), only the closed tasks for a status of theirs, and only its own for an open
// status.
export function showsStatus(filterStatus, status) {
  if (filterStatus === null) return true;
  return status === CLOSED ? isClosedFilter({ status: filterStatus }) : status === filterStatus;
}

// Returns {view, filter, edit, noteFilter, note} from a hash: "board" for `#kanban`, "graph" for `#graph`, "links"
// for `#links`, "notes" for `#notes`, "settings" for `#settings`, "list" otherwise. Unknown keys, a kind or status not
// among its values, blank values, and a page that is not an integer of 2 or more (or that is given with the open
// tasks) are ignored. The settings have no filter, and `editor` (the editor open, see editorOf; null in the other
// views). The notes have no filter of the tasks, but the notes' filter `noteFilter` (see parseNoteFilter;
// NO_NOTE_FILTER in the other views) and `note` (the ID of the note open, from `note`: a positive integer, else null;
// null in the other views).
export function parseHash(hash) {
  const text = hash.startsWith("#") ? hash.slice(1) : hash;
  const at = text.indexOf("?");
  const params = new URLSearchParams(at < 0 ? "" : text.slice(at + 1));
  const name = at < 0 ? text : text.slice(0, at);
  const view = Object.hasOwn(HASH_VIEWS, name) ? HASH_VIEWS[name] : "list";
  const notes = { noteFilter: NO_NOTE_FILTER, note: null };
  if (view === "settings") return { view, filter: NO_FILTER, editor: editorOf(params), ...notes };
  if (view === "notes") {
    return { view, filter: NO_FILTER, editor: null, noteFilter: parseNoteFilter(params), note: noteIdOf(params) };
  }
  const kind = params.get("kind");
  const status = params.get("status");
  const filter = {
    labels: [...new Set(params.getAll("label").map(filled).filter((label) => label !== null))],
    bucket: filled(params.get("bucket")),
    assignee: filled(params.get("assignee")),
    kind: KINDS.includes(kind) ? kind : null,
    status: STATUSES.includes(status) ? status : null,
    q: filled(params.get("q")),
    page: null,
  };
  const page = isClosedFilter(filter) ? pageOf(params.get("page")) : null;
  return { view, filter: { ...filter, page }, editor: null, ...notes };
}

// The key of the settings' hash that names the editor open, by its kind: a label's or a bucket's (the editor of one
// label or one bucket opens at a time).
const EDITOR_KEYS = { label: "edit", bucket: "bucket" };

// Returns the editor the settings' hash's query (`params`) names: {kind, name}, `kind` "label" (from `edit`) or "bucket"
// (from `bucket`), a label's when both are given; null for none.
function editorOf(params) {
  for (const [kind, key] of Object.entries(EDITOR_KEYS)) {
    const name = params.get(key);
    if (name !== null) return { kind, name };
  }
  return null;
}

// The states of the notes the notes' filter shows (as GET /api/notes takes them): the notes not archived, the archived
// ones, and all.
export const NOTE_STATES = ["active", "archived", "all"];
const DEFAULT_NOTE_STATE = "active";

// The notes' filter: people and labels a note must all have, the bucket (NO_BUCKET for the notes without one) and the
// text of its title or body (null for any), and its state (one of NOTE_STATES).
export const NO_NOTE_FILTER = Object.freeze({
  people: [],
  bucket: null,
  labels: [],
  q: null,
  state: DEFAULT_NOTE_STATE,
});

// Returns the values of a repeated key of `params`, trimmed, without the blank ones and the repeated ones.
function filledAll(params, key) {
  return [...new Set(params.getAll(key).map(filled).filter((value) => value !== null))];
}

// Returns the notes' filter of a hash's query (`params`): a state not among NOTE_STATES is the default one.
function parseNoteFilter(params) {
  const state = params.get("state");
  return {
    people: filledAll(params, "person"),
    bucket: filled(params.get("bucket")),
    labels: filledAll(params, "label"),
    q: filled(params.get("q")),
    state: NOTE_STATES.includes(state) ? state : DEFAULT_NOTE_STATE,
  };
}

// Returns the ID of the note open of a hash's query (`params`): its `note` when a positive integer, else null.
function noteIdOf(params) {
  const value = params.get("note");
  if (value === null || !/^\d+$/.test(value)) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) && id >= 1 ? id : null;
}

// Returns the query of the conditions of the notes' filter, in the order person, bucket, label, q, state (the default
// state left out), as both the hash and GET /api/notes take them.
export function noteQuery(filter) {
  const params = new URLSearchParams();
  for (const person of filter.people) params.append("person", person);
  if (filter.bucket !== null) params.set("bucket", filter.bucket);
  for (const label of filter.labels) params.append("label", label);
  if (filter.q !== null) params.set("q", filter.q);
  if (filter.state !== DEFAULT_NOTE_STATE) params.set("state", filter.state);
  return params.toString();
}

// Returns the hash of the notes with the notes' filter and the note open (none for null), e.g.
// "#notes?label=設計&note=3" (percent-encoded).
export function notesHash(filter, note) {
  const query = [noteQuery(filter), note === null ? "" : `note=${note}`].filter((part) => part !== "").join("&");
  return `#notes${query === "" ? "" : `?${query}`}`;
}

// Returns the hash of the notes narrowed by one condition (`key`: "label" or "bucket") to `name`, the name by
// encodeURIComponent (the links of the label panel and the settings).
export function notesOfHash(key, name) {
  return `#notes?${key}=${encodeURIComponent(name)}`;
}

// Returns whether the notes' filter has any condition (a state other than the default one is one).
export function isNoteFiltered(filter) {
  return (
    filter.people.length > 0 ||
    filter.labels.length > 0 ||
    filter.bucket !== null ||
    filter.q !== null ||
    filter.state !== DEFAULT_NOTE_STATE
  );
}

// Returns the page of a hash's `page`: an integer of 2 or more, or null.
function pageOf(value) {
  if (value === null || !/^\d+$/.test(value)) return null;
  const page = Number(value);
  return Number.isSafeInteger(page) && page >= 2 ? page : null;
}

// Returns the query of the filter's labels and of the given keys that are set.
function queryOf(filter, keys) {
  const params = new URLSearchParams();
  for (const label of filter.labels) params.append("label", label);
  for (const key of keys) if (filter[key] !== null) params.set(key, filter[key]);
  return params.toString();
}

// Returns the hash of a view ("list", "board", "graph", or "links") and a filter, e.g. "#kanban?label=バグ"
// (percent-encoded). The settings' hash comes from settingsHash.
export function hashOf(view, filter) {
  const query = queryOf(filter, HASH_KEYS);
  const name = Object.keys(HASH_VIEWS).find((key) => HASH_VIEWS[key] === view) ?? "";
  return `#${name}${query === "" ? "" : `?${query}`}`;
}

// Returns the hash of the settings with `editor` ({kind, name}, as parseHash gives it) open (none for null), e.g.
// "#settings?edit=バグ" for a label's, "#settings?bucket=案件X" for a bucket's (percent-encoded).
export function settingsHash(editor) {
  if (editor === null) return "#settings";
  return `#settings?${new URLSearchParams({ [EDITOR_KEYS[editor.kind]]: editor.name })}`;
}

// Returns the query of the conditions of a filter for the closed tasks (GET /api/closed and GET /api/closed/groups):
// its status only when it is done or canceled (both closed statuses otherwise).
export function closedConditions(filter) {
  const status = CLOSED_STATUSES.includes(filter.status) ? filter.status : null;
  return queryOf({ ...filter, status }, CONDITION_KEYS);
}

// Returns the query of GET /api/closed for the conditions of a filter (see closedConditions) and a page.
export function closedQuery(filter, page) {
  const query = closedConditions(filter);
  return `${query === "" ? "" : `${query}&`}page=${page}`;
}

// Returns whether the filter has any condition (a status other than the open tasks' is one).
export function isFiltered(filter) {
  return filter.labels.length > 0 || CONDITION_KEYS.some((key) => filter[key] !== null);
}

// Returns whether a task meets every condition of the filter (the title text compared after toLowerCase()).
export function matches(task, filter) {
  const equals = (key) => filter[key] === null || filter[key] === task[key];
  return (
    filter.labels.every((label) => task.labels.includes(label)) &&
    (filter.bucket === null || inBucket(task, filter.bucket)) &&
    equals("assignee") &&
    equals("kind") &&
    equals("status") &&
    (filter.q === null || task.title.toLowerCase().includes(filter.q.toLowerCase()))
  );
}

// Returns the filter with the conditions of `changes` set, on the first page (see NO_FILTER).
export function withConditions(filter, changes) {
  return { ...filter, ...changes, page: null };
}

// Returns the filter with a label added (the same filter if it has it).
export function withLabel(filter, name) {
  return filter.labels.includes(name) ? filter : withConditions(filter, { labels: [...filter.labels, name] });
}

// Returns the filter with the assignee `name`, or with no assignee when it has that one (on the sidebar).
export function toggleAssignee(filter, name) {
  return withConditions(filter, { assignee: filter.assignee === name ? null : name });
}

// Returns the filter with the bucket `name` (NO_BUCKET for none), or with no bucket when it has that one (on the
// sidebar).
export function toggleBucket(filter, name) {
  return withConditions(filter, { bucket: filter.bucket === name ? null : name });
}

// Returns the filter without a label when it has it, else with it added (on the sidebar).
export function toggleLabel(filter, name) {
  const labels = filter.labels.includes(name) ? filter.labels.filter((l) => l !== name) : [...filter.labels, name];
  return withConditions(filter, { labels });
}

// Wires the filter bar inside `root` once and returns {render(filter, {labels, buckets, assignees, counts})}:
// `labels` from GET /api/labels, `buckets` (see bucketsOf) and `assignees` the names to choose from, `counts` how many
// tasks of each status match the filter but its status. `onChange(filter)` runs with the filter a control sets, made
// from the filter the last change set (not the one drawn last, which lags while the page loads).
export function createFilterBar(root, onChange) {
  let filter = NO_FILTER;
  const search = root.querySelector("#filter-search");
  const clear = root.querySelector("#filter-clear");
  const labelMenu = root.querySelector("#filter-label");
  const set = (next) => {
    filter = next;
    onChange(next);
  };
  const change = (changes) => set(withConditions(filter, changes));
  const picker = createLabelPicker(labelMenu.querySelector(".picker"), {
    onToggle: (name, checked) =>
      change({ labels: checked ? [...filter.labels, name] : filter.labels.filter((l) => l !== name) }),
  });
  search.addEventListener("change", () => change({ q: filled(search.value) }));
  clear.addEventListener("click", () => set(NO_FILTER));

  function render(next, { labels, buckets, assignees, counts }) {
    filter = next;
    search.value = filter.q ?? "";
    clear.disabled = !isFiltered(filter);
    const count = filter.labels.length;
    labelMenu.querySelector("summary").textContent = count === 0 ? "ラベル" : `ラベル (${count})`;
    picker.render(labels, filter.labels);
    const names = [...new Set([...assignees, ...(filter.assignee === null ? [] : [filter.assignee])])].sort();
    const pick = (key) => (value) => change({ [key]: value });
    const bucketChoices = options(withBucket(buckets, filter.bucket), String);
    drawChoice(root.querySelector("#filter-bucket"), "バケット", bucketChoices, filter.bucket, pick("bucket"));
    drawChoice(root.querySelector("#filter-assignee"), "担当", options(names, String), filter.assignee, pick("assignee"));
    drawChoice(root.querySelector("#filter-kind"), "種別", options(KINDS, kindLabel), filter.kind, pick("kind"));
    drawStatusChoice(root.querySelector("#filter-status"), filter.status, counts, pick("status"));
  }

  return { render };
}

// Returns the buckets to choose from with the filter's `bucket` among them (when not null): a name in the order of
// sort(), NO_BUCKET last.
export function withBucket(buckets, bucket) {
  if (bucket === null || buckets.includes(bucket)) return buckets;
  if (bucket === NO_BUCKET) return [...buckets, NO_BUCKET];
  const names = [...buckets.filter((name) => name !== NO_BUCKET), bucket].sort();
  return buckets.includes(NO_BUCKET) ? [...names, NO_BUCKET] : names;
}

// Returns the choices of a menu: `すべて` (null) and one per value, shown with `text(value)`.
export function options(values, text) {
  return [{ value: null, text: "すべて" }, ...values.map((value) => ({ value, text: text(value) }))];
}

// Draws a menu that chooses one value: its summary (`<name>: <value>` when one is chosen) and its items.
// `onPick(value)` runs on a click of an item, after the menu closes.
export function drawChoice(menu, name, choices, selected, onPick) {
  const chosen = choices.find((choice) => choice.value !== null && choice.value === selected);
  menu.querySelector("summary").textContent = chosen === undefined ? name : `${name}: ${chosen.text}`;
  const items = choices.map((choice) =>
    menuItem(menu, choice.value === selected, [choice.text], "menu-item", () => onPick(choice.value)),
  );
  menu.querySelector(".menu-list").replaceChildren(...items);
}

// Draws the menu of the status: the heading of the open tasks (null) and their statuses, then the heading of the
// closed tasks ("closed") and their statuses, each with how many of `counts` (by status) it has on its right. Its
// summary is `状態: <value>` (`open` for null). `onPick(value)` runs on a click of a row, after the menu closes.
function drawStatusChoice(menu, selected, counts, onPick) {
  menu.querySelector("summary").textContent = `状態: ${selected ?? "open"}`;
  const row = (value, text, count, className) =>
    menuItem(menu, value === selected, [text, countOf(count)], `menu-item ${className}`, () => onPick(value));
  const group = (value, text, statuses) => [
    row(value, text, statuses.reduce((total, status) => total + counts[status], 0), "menu-group"),
    ...statuses.map((status) => row(status, statusText(status), counts[status], "menu-sub")),
  ];
  menu
    .querySelector(".menu-list")
    .replaceChildren(...group(null, "● open", OPEN_STATUSES), ...group(CLOSED, "○ closed", CLOSED_STATUSES));
}

// Returns the count on the right of a row of a menu.
function countOf(count) {
  const span = document.createElement("span");
  span.className = "menu-count";
  span.textContent = String(count);
  return span;
}

// Returns one item of a menu: a button of `className` showing `contents`, pressed when `pressed`, whose click closes
// the menu and runs `onClick()`.
export function menuItem(menu, pressed, contents, className, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.setAttribute("aria-pressed", String(pressed));
  button.append(...contents);
  button.addEventListener("click", () => {
    menu.open = false;
    onClick();
  });
  const li = document.createElement("li");
  li.append(button);
  return li;
}

// Draws the links of the filter's label below the filter bar in `root`: `<chip> のリンク:` and the links in a row
// (see inlineLinks), when the filter has exactly one label and `labels` (from GET /api/labels) gives it links;
// otherwise hides `root`. `onOpen(name, index, action)` opens a local link.
export function drawLabelLinks(root, filter, labels, onOpen) {
  const name = filter.labels.length === 1 ? filter.labels[0] : null;
  const links = labels.find((label) => label.name === name)?.links ?? [];
  drawBarLinks(root, links, () => labelChip(name), (index, action) => onOpen(name, index, action));
}

// Draws the links of the filter's bucket below the filter bar in `root`: `<name> のリンク:` and the links in a row (see
// inlineLinks), when the filter has a bucket by its name (not NO_BUCKET) and `buckets` (from GET /api/buckets) gives
// it links; otherwise hides `root`. `onOpen(name, index, action)` opens a local link.
export function drawBucketLinks(root, filter, buckets, onOpen) {
  const name = filter.bucket === NO_BUCKET ? null : filter.bucket;
  const links = buckets.find((bucket) => bucket.name === name)?.links ?? [];
  drawBarLinks(root, links, () => name, (index, action) => onOpen(name, index, action));
}

// Draws `links` below the filter bar in `root`: `<name> のリンク:` (`name()` gives the name's node) and the links in a
// row (see inlineLinks), each local one opened with `onOpen(index, action)`; hides `root` without a link.
function drawBarLinks(root, links, name, onOpen) {
  root.hidden = links.length === 0;
  if (links.length === 0) {
    root.replaceChildren();
    return;
  }
  const head = document.createElement("span");
  head.className = "label-links-head";
  head.append(name(), " のリンク:");
  root.replaceChildren(head, ...inlineLinks(links, onOpen));
}
