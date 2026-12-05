// The notes view: its filter bar (people, bucket, labels, text, and state, the notes' filter of the hash) and the list
// of the notes that match it, one row a note, the latest date first.

import {
  drawChoice,
  isNoteFiltered,
  NO_BUCKET,
  NO_NOTE_FILTER,
  NOTE_STATES,
  options,
  withBucket,
} from "./filter.js";
import { createLabelPicker, labelChips } from "./labels.js";

// How the state choice names each state of NOTE_STATES.
const STATE_TEXTS = { active: "アーカイブを除く", archived: "アーカイブだけ", all: "すべて" };
// The mark of an archived note, before its title (also in the task's detail panel).
export const ARCHIVED_TEXT = "アーカイブ";

// Returns the names of `field` ("people" or "labels") of the notes with how many notes have each, in the order of
// sort(): [{name, count}].
function countsOf(notes, field) {
  const counts = new Map();
  for (const note of notes) for (const name of note[field]) counts.set(name, (counts.get(name) ?? 0) + 1);
  return [...counts.keys()].sort().map((name) => ({ name, count: counts.get(name) }));
}

// Returns the buckets of the notes to choose from: their names in the order of sort(), then NO_BUCKET when one of them
// has none.
function bucketsOfNotes(notes) {
  const names = [...new Set(notes.map((note) => note.bucket).filter((name) => name !== null))].sort();
  return notes.some((note) => note.bucket === null) ? [...names, NO_BUCKET] : names;
}

// Returns a person's name as a row of the people's picker shows it.
function personName(name) {
  const span = document.createElement("span");
  span.className = "picker-name";
  span.textContent = name;
  return span;
}

// Returns the mark of an archived note.
export function archivedMark() {
  const mark = document.createElement("span");
  mark.className = "note-archived muted";
  mark.textContent = ARCHIVED_TEXT;
  return mark;
}

// Wires the filter bar of the notes inside `bar` and the list inside `root` once, and returns {render({notes, all,
// filter, open}), mark(open)}: `notes` the notes that match `filter` (GET /api/notes with it), `all` every note (GET
// /api/notes?state=all, whose values the menus offer), and `open` the ID of the note open in its panel (null for none),
// whose row is marked; mark(open) marks another row. `onFilter(filter)` runs with the notes' filter a control sets,
// made from the filter the last change set (not the one drawn last, which lags while the notes load); `onOpen(id)` on
// a click of a row.
export function createNotesView(root, bar, { onFilter, onOpen }) {
  let filter = NO_NOTE_FILTER;
  const list = root.querySelector("#note-list");
  const empty = root.querySelector("#notes-empty");
  const search = bar.querySelector("#note-search");
  const personMenu = bar.querySelector("#note-person");
  const labelMenu = bar.querySelector("#note-label");
  const set = (next) => {
    filter = next;
    onFilter(next);
  };
  const change = (changes) => set({ ...filter, ...changes });
  const toggled = (names, name, checked) => (checked ? [...names, name] : names.filter((n) => n !== name));
  const people = createLabelPicker(personMenu.querySelector(".picker"), {
    onToggle: (name, checked) => change({ people: toggled(filter.people, name, checked) }),
    show: personName,
  });
  const labels = createLabelPicker(labelMenu.querySelector(".picker"), {
    onToggle: (name, checked) => change({ labels: toggled(filter.labels, name, checked) }),
  });
  search.addEventListener("change", () => change({ q: search.value.trim() || null }));
  bar.querySelector("#note-clear").addEventListener("click", () => set(NO_NOTE_FILTER));

  function drawBar(all) {
    search.value = filter.q ?? "";
    bar.querySelector("#note-clear").disabled = !isNoteFiltered(filter);
    drawPicked(personMenu, "人", filter.people.length);
    people.render(countsOf(all, "people"), filter.people);
    drawPicked(labelMenu, "ラベル", filter.labels.length);
    labels.render(countsOf(all, "labels"), filter.labels);
    const buckets = options(withBucket(bucketsOfNotes(all), filter.bucket), String);
    drawChoice(bar.querySelector("#note-bucket"), "バケット", buckets, filter.bucket, (bucket) => change({ bucket }));
    const states = NOTE_STATES.map((state) => ({ value: state, text: STATE_TEXTS[state] }));
    drawChoice(bar.querySelector("#note-state"), "状態", states, filter.state, (state) => change({ state }));
  }

  function mark(open) {
    for (const row of list.children) row.setAttribute("aria-current", String(row.dataset.id === String(open)));
  }

  return {
    render({ notes, all, filter: next, open }) {
      filter = next;
      drawBar(all);
      list.replaceChildren(...notes.map((note) => noteRow(note, onOpen)));
      mark(open);
      empty.hidden = notes.length > 0;
      empty.textContent = all.length === 0 ? "メモはありません" : "条件に合うメモはありません";
    },
    mark,
  };
}

// Draws the summary of a menu that picks several values: `<name>` or `<name> (<count>)`.
function drawPicked(menu, name, count) {
  menu.querySelector("summary").textContent = count === 0 ? name : `${name} (${count})`;
}

// Returns the row of a note: `<date>  <title>` (the title after the mark of an archived note), then the line of its
// people, bucket, label chips, and `タスク <n>`, those it has. `onOpen(id)` runs on a click.
function noteRow(note, onOpen) {
  const li = document.createElement("li");
  li.className = "issue note-row";
  li.dataset.id = String(note.id);
  const head = document.createElement("div");
  head.className = "issue-head";
  const date = document.createElement("span");
  date.className = "note-date";
  date.textContent = note.date;
  const title = document.createElement("span");
  title.className = "issue-title";
  title.textContent = note.title;
  head.append(date, ...(note.archived ? [archivedMark()] : []), title);
  li.append(head);
  const parts = [
    ...(note.people.length > 0 ? [note.people.join(", ")] : []),
    ...(note.bucket === null ? [] : [note.bucket]),
    ...(note.labels.length > 0 ? [labelChips(note.labels)] : []),
    ...(note.tasks.length > 0 ? [`タスク ${note.tasks.length}`] : []),
  ];
  if (parts.length > 0) {
    const meta = document.createElement("div");
    meta.className = "issue-meta muted";
    parts.forEach((part, i) => meta.append(...(i === 0 ? [part] : [" · ", part])));
    li.append(meta);
  }
  li.addEventListener("click", () => onOpen(note.id));
  return li;
}
