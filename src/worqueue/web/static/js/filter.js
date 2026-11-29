// Keeps the filter of the list and the board: reads and writes it with the view in the URL's hash
// (`#<view>?<query>`), tells which tasks match it, and draws the filter bar. The graph keeps the filter in its
// hash without narrowing by it.

import { createLabelPicker } from "./labels.js";
import { kindLabel } from "./queue.js";

// The view of each name in the hash other than the list's (the list for any other name).
const HASH_VIEWS = { kanban: "board", graph: "graph" };
const KINDS = ["manage", "implement"];
const STATUSES = ["todo", "doing", "waiting"];
// The keys of the hash's query other than `label`, in their order; the done tasks are read without `status`.
const HASH_KEYS = ["assignee", "kind", "status", "q"];
const DONE_KEYS = ["assignee", "kind", "q"];

// The filter: labels a task must all have, and the assignee, kind, status, and title text (null for any).
export const NO_FILTER = Object.freeze({ labels: [], assignee: null, kind: null, status: null, q: null });

// Returns a value trimmed, or null when it is missing or blank (the server refuses a blank one).
function filled(value) {
  const text = (value ?? "").trim();
  return text === "" ? null : text;
}

// Returns {view, filter} from a hash: "board" for `#kanban`, "graph" for `#graph`, "list" otherwise. Unknown keys,
// a kind or status not among its values, and blank values are ignored.
export function parseHash(hash) {
  const text = hash.startsWith("#") ? hash.slice(1) : hash;
  const at = text.indexOf("?");
  const params = new URLSearchParams(at < 0 ? "" : text.slice(at + 1));
  const name = at < 0 ? text : text.slice(0, at);
  const kind = params.get("kind");
  const status = params.get("status");
  return {
    view: Object.hasOwn(HASH_VIEWS, name) ? HASH_VIEWS[name] : "list",
    filter: {
      labels: [...new Set(params.getAll("label").map(filled).filter((label) => label !== null))],
      assignee: filled(params.get("assignee")),
      kind: KINDS.includes(kind) ? kind : null,
      status: STATUSES.includes(status) ? status : null,
      q: filled(params.get("q")),
    },
  };
}

// Returns the query of the filter's labels and of the given keys that are set.
function queryOf(filter, keys) {
  const params = new URLSearchParams();
  for (const label of filter.labels) params.append("label", label);
  for (const key of keys) if (filter[key] !== null) params.set(key, filter[key]);
  return params.toString();
}

// Returns the hash of a view ("list", "board", or "graph") and a filter, e.g. "#kanban?label=バグ"
// (percent-encoded).
export function hashOf(view, filter) {
  const query = queryOf(filter, HASH_KEYS);
  const name = Object.keys(HASH_VIEWS).find((key) => HASH_VIEWS[key] === view) ?? "";
  return `#${name}${query === "" ? "" : `?${query}`}`;
}

// Returns the query of GET /api/done for a filter (without the status: those tasks are all done).
export function doneQuery(filter) {
  return queryOf(filter, DONE_KEYS);
}

// Returns whether the filter has any condition.
export function isFiltered(filter) {
  return filter.labels.length > 0 || HASH_KEYS.some((key) => filter[key] !== null);
}

// Returns whether a task meets every condition of the filter (the title text compared after toLowerCase()).
export function matches(task, filter) {
  const equals = (key) => filter[key] === null || filter[key] === task[key];
  return (
    filter.labels.every((label) => task.labels.includes(label)) &&
    equals("assignee") &&
    equals("kind") &&
    equals("status") &&
    (filter.q === null || task.title.toLowerCase().includes(filter.q.toLowerCase()))
  );
}

// Returns the filter with a label added (the same filter if it has it).
export function withLabel(filter, name) {
  return filter.labels.includes(name) ? filter : { ...filter, labels: [...filter.labels, name] };
}

// Wires the filter bar inside `root` once and returns {render(filter, {labels, assignees})}: `labels` from
// GET /api/labels, `assignees` the names to choose from. `onChange(filter)` runs with the filter a control sets.
export function createFilterBar(root, onChange) {
  let filter = NO_FILTER;
  const search = root.querySelector("#filter-search");
  const clear = root.querySelector("#filter-clear");
  const labelMenu = root.querySelector("#filter-label");
  const picker = createLabelPicker(labelMenu.querySelector(".picker"), {
    onToggle: (name, checked) =>
      onChange({ ...filter, labels: checked ? [...filter.labels, name] : filter.labels.filter((l) => l !== name) }),
  });
  search.addEventListener("change", () => onChange({ ...filter, q: filled(search.value) }));
  clear.addEventListener("click", () => onChange(NO_FILTER));

  function render(next, { labels, assignees }) {
    filter = next;
    search.value = filter.q ?? "";
    clear.hidden = !isFiltered(filter);
    const count = filter.labels.length;
    labelMenu.querySelector("summary").textContent = count === 0 ? "ラベル" : `ラベル (${count})`;
    picker.render(labels, filter.labels);
    const names = [...new Set([...assignees, ...(filter.assignee === null ? [] : [filter.assignee])])].sort();
    const pick = (key) => (value) => onChange({ ...filter, [key]: value });
    drawChoice(root.querySelector("#filter-assignee"), "担当", options(names, String), filter.assignee, pick("assignee"));
    drawChoice(root.querySelector("#filter-kind"), "種別", options(KINDS, kindLabel), filter.kind, pick("kind"));
    drawChoice(root.querySelector("#filter-status"), "状態", options(STATUSES, String), filter.status, pick("status"));
  }

  return { render };
}

// Returns the choices of a menu: `すべて` (null) and one per value, shown with `text(value)`.
function options(values, text) {
  return [{ value: null, text: "すべて" }, ...values.map((value) => ({ value, text: text(value) }))];
}

// Draws a menu that chooses one value: its summary (`<name>: <value>` when one is chosen) and its items.
// `onPick(value)` runs on a click of an item, after the menu closes.
function drawChoice(menu, name, choices, selected, onPick) {
  const chosen = choices.find((choice) => choice.value !== null && choice.value === selected);
  menu.querySelector("summary").textContent = chosen === undefined ? name : `${name}: ${chosen.text}`;
  const items = choices.map((choice) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "menu-item";
    button.setAttribute("aria-pressed", String(choice.value === selected));
    button.textContent = choice.text;
    button.addEventListener("click", () => {
      menu.open = false;
      onPick(choice.value);
    });
    const li = document.createElement("li");
    li.append(button);
    return li;
  });
  menu.querySelector(".menu-list").replaceChildren(...items);
}
