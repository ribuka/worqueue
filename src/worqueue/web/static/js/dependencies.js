// Draws the dependency chips of the detail panel and the popup that picks dependencies: the tasks of the queue,
// the dependencies out of it, and the closed tasks found by the text typed.

import { getClosed, getTask } from "./api.js";
import { NO_FILTER } from "./filter.js";

const CLOSED_STATUSES = ["done", "canceled"];
// How long the typing must stop before the closed tasks are searched.
const SEARCH_DELAY_MS = 300;
// How many closed tasks of the search are shown (from the first page of GET /api/closed).
const SEARCH_LIMIT = 20;
const STATUS_TEXTS = { done: "✓ done", canceled: "⊘ canceled" };

// Returns the text the input is compared by: trimmed, without one leading "#".
export function typedText(input) {
  const trimmed = input.trim();
  return trimmed.startsWith("#") ? trimmed.slice(1) : trimmed;
}

// Returns whether a task ({id, title}, its title null when it has no file) matches `typed` (from typedText): any
// task when empty; for digits only, an ID starting with them or a title containing them; otherwise a title
// containing it (compared after toLowerCase()).
export function matchesDependency(task, typed) {
  if (typed === "") return true;
  const lower = typed.toLowerCase();
  const inTitle = task.title !== null && task.title.toLowerCase().includes(lower);
  return inTitle || (/^\d+$/.test(typed) && String(task.id).startsWith(typed));
}

// Returns the text of a dependency: "#<ID> <title>", or "#<ID>（ファイルなし）" when it has no file.
export function dependencyText(dependency) {
  return dependency.title === null ? `#${dependency.id}（ファイルなし）` : `#${dependency.id} ${dependency.title}`;
}

// Returns the chips of `dependencies` ([{id, title}]) in their order, in one container. They do nothing on a click.
export function dependencyChips(dependencies) {
  const span = document.createElement("span");
  span.className = "dependencies";
  for (const dependency of dependencies) {
    const chip = document.createElement("span");
    chip.className = "dependency";
    chip.textContent = dependencyText(dependency);
    span.append(chip);
  }
  return span;
}

// Wires the list of candidates inside `root` (an input that narrows it and a `.picker-list`) and returns
// {render(queue, selected, self), clear()}. `queue` is the tasks of GET /api/queue, `selected` the dependencies
// picked ([{id, title, status}], checked and listed even when not in the queue), and `self` the ID of the task
// being edited, never listed. `onToggle(dependency, checked)` runs when a box changes; `onError(message)` shows
// an error of the search.
export function createDependencyPicker(root, { onToggle, onError }) {
  const input = root.querySelector("input");
  const list = root.querySelector(".picker-list");
  let queue = [];
  let selected = [];
  let self = null;
  let closed = [];
  let timer = null;
  // Counts the searches started and the inputs: only the response of the last one is shown.
  let generation = 0;

  function draw() {
    const typed = typedText(input.value);
    const picked = new Set(selected.map((d) => d.id));
    const row = (dependency) => checkItem(dependency, picked.has(dependency.id), onToggle);
    const queued = new Set(queue.map((task) => task.id));
    const outside = selected.filter((d) => !queued.has(d.id) && matchesDependency(d, typed));
    const shown = new Set([self, ...selected.filter((d) => !queued.has(d.id)).map((d) => d.id)]);
    const found = typed === "" ? [] : closed.filter((task) => !shown.has(task.id));
    const items = queue.filter((task) => task.id !== self && matchesDependency(task, typed)).map(row);
    if (outside.length > 0) items.push(heading("キューに無い依存先"), ...outside.map(row));
    if (found.length > 0) items.push(heading("閉じたタスク"), ...found.map(row));
    if (items.length === 0) items.push(none());
    list.replaceChildren(...items);
  }

  // Drops the closed tasks found for the text before and searches them for the text typed, once the typing has
  // stopped.
  function schedule() {
    generation++;
    clearTimeout(timer);
    closed = [];
    const typed = typedText(input.value);
    if (typed === "") return;
    timer = setTimeout(() => search(typed, ++generation), SEARCH_DELAY_MS);
  }

  // Reads the closed tasks whose title contains `typed`, and the task whose ID is `typed` if closed; shows them,
  // or the error, only if no other search or input came after.
  async function search(typed, mine) {
    try {
      const byTitle = getClosed({ ...NO_FILTER, q: typed }, 1);
      const byId = /^\d+$/.test(typed) ? getTask(typed).catch(ignoreMissing) : Promise.resolve(null);
      const [response, one] = await Promise.all([byTitle, byId]);
      if (mine !== generation) return;
      const exact = one !== null && CLOSED_STATUSES.includes(one.task.status) ? [one.task] : [];
      const tasks = response.tasks.slice(0, SEARCH_LIMIT).filter((task) => !exact.some((e) => e.id === task.id));
      closed = [...exact, ...tasks];
      draw();
    } catch (error) {
      if (mine === generation) onError(error.message);
    }
  }

  input.addEventListener("input", () => {
    schedule();
    draw();
  });
  // Enter in the picker never submits the form around it.
  root.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target instanceof HTMLInputElement) event.preventDefault();
  });

  return {
    render(nextQueue, nextSelected, nextSelf) {
      queue = nextQueue;
      selected = nextSelected;
      self = nextSelf;
      draw();
    },
    // Empties the input and drops the closed tasks found.
    clear() {
      input.value = "";
      schedule();
      draw();
    },
  };
}

// Turns the 400 of a task that does not exist into null; other errors stay.
function ignoreMissing(error) {
  if (error.status === 400) return null;
  throw error;
}

// Returns the text of a status: closed ones with their mark.
function statusText(status) {
  return STATUS_TEXTS[status] ?? status;
}

// Returns the row of one candidate: its box, "#<ID>", its title, and its status (or "#<ID>（ファイルなし）").
function checkItem(dependency, checked, onToggle) {
  const label = document.createElement("label");
  label.className = "picker-item";
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = checked;
  const { id, title, status } = dependency;
  box.addEventListener("change", () => onToggle({ id, title, status }, box.checked));
  const number = document.createElement("span");
  number.className = "dependency-id";
  label.append(box, number);
  if (title === null) {
    number.textContent = dependencyText(dependency);
  } else {
    number.textContent = `#${id}`;
    const name = document.createElement("span");
    name.className = "dependency-title";
    name.textContent = title;
    const state = document.createElement("span");
    state.className = "picker-count muted";
    state.textContent = statusText(status);
    label.append(name, state);
  }
  const li = document.createElement("li");
  li.append(label);
  return li;
}

// Returns the heading of a group of rows.
function heading(text) {
  const li = document.createElement("li");
  li.className = "picker-heading muted";
  li.textContent = text;
  return li;
}

// Returns the row shown when no candidate is left.
function none() {
  const li = document.createElement("li");
  li.className = "muted";
  li.textContent = "候補はありません";
  return li;
}
