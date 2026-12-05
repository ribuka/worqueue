// Calls the server's API and turns its error responses into ApiError.

import { closedConditions, closedQuery, noteQuery } from "./filter.js";

// An error response: the HTTP status and the message to show.
export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// Sends one request with an optional JSON body; returns the parsed JSON, or throws ApiError.
async function request(method, path, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = response.status === 422 ? "入力が正しくありません" : data.error ?? `エラー（${response.status}）`;
    throw new ApiError(response.status, message);
  }
  return data;
}

// Returns {tables: [{start, end, nested}]}: the lines (from 0, the end excluded) of each table of the Markdown `text`,
// as the server shows it, and whether it is in a list or a quote. Reads nothing of data/.
export const getTableRanges = (text) => request("POST", "/api/markdown/tables", { text });

// Returns {version, memory_bytes, memory_refresh_seconds}: the server's version, its resident memory in bytes (null
// when the interval is 0), and the seconds between two reads of it. Reads nothing of data/.
export const getStatus = () => request("GET", "/api/status");

// Returns {tasks, version, task_versions}: the queue from the top, the version of queue.md, and of each task file.
export const getQueue = () => request("GET", "/api/queue");

// Returns {suggestions: [{task, reasons}]}: the tasks of the queue with reorder suggestions, in queue order, each
// with its reasons (the JSON of `wq suggest --json`).
export const getSuggest = () => request("GET", "/api/suggest");

// Returns {tasks, total, counts, page, per_page, task_versions}: one page (from 1) of the closed tasks that match the
// filter (its status one of done and canceled, or null for both), the largest ID first; how many match; how many of
// each closed status match the filter but its status; and the versions of the tasks of the page.
export const getClosed = (filter, page) => request("GET", `/api/closed?${closedQuery(filter, page)}`);

// Returns {groups: [{value, total, tasks}], task_versions}: the closed tasks that match the filter (as getClosed),
// grouped by `by` ("bucket" or "assignee"; the value null for the tasks without a bucket, last): how many each value
// has, and its 20 largest IDs; with the versions of those tasks.
export const getClosedGroups = (by, filter) => {
  const query = closedConditions(filter);
  return request("GET", `/api/closed/groups?by=${by}${query === "" ? "" : `&${query}`}`);
};

// Returns {tasks, missing}: the tasks of the dependency graph (the queue in queue order, then the direct dependencies
// out of it by ID, with a null position) and the IDs of the dependencies without a file.
export const getGraph = () => request("GET", "/api/graph");

// Returns {labels: [{name, count, links, color}], version}: every label of the tasks (closed ones too) and of
// labels.yml (a count of 0 when no task has it), in the order of the names, with its links ([{url, title}]) and color
// (#rrggbb or null); and the version of labels.yml.
export const getLabels = () => request("GET", "/api/labels");

// Returns {buckets: [{name, count, note_count, links}], version}: every bucket of the tasks and the notes (closed and
// archived ones too) and of buckets.yml (a count of 0 when no task has it), in the order of the names, with how many
// tasks and notes have it and its links ([{url, title}]); and the version of buckets.yml.
export const getBuckets = () => request("GET", "/api/buckets");

// The path of a bucket's routes: its name percent-encoded, "/" too, as a label's.
const bucketPath = (name) => `/api/buckets/${encodeURIComponent(name)}`;

// Changes a bucket's links in buckets.yml read at `version` to `links` ([{url, title}], whole); returns {name, links}.
export const editBucket = (name, version, links) => request("PATCH", bucketPath(name), { version, links });

// Renames a bucket on every task, merging it into `newName` when `merge` is true and that is a bucket; returns
// {bucket, tasks, notes}.
export const renameBucket = (name, newName, merge) =>
  request("POST", `${bucketPath(name)}/rename`, { name: newName, merge });

// Asks the server to open a bucket's local link (its index in buckets.yml, read at `version`), as openLink does a
// task's; returns {opened}.
export const openBucketLink = (name, version, index, action) =>
  request("POST", `${bucketPath(name)}/links/${index}/open`, { version, action });

// The path of a label's routes: its name percent-encoded, "/" too (the server takes the name as a path).
const labelPath = (name) => `/api/labels/${encodeURIComponent(name)}`;

// Changes a label in labels.yml read at `version`: `fields` has its whole links ([{url, title}]), its color (#rrggbb,
// or null for the one from its name), or both; returns {name, links, color}.
export const editLabel = (name, version, fields) => request("PATCH", labelPath(name), { version, ...fields });

// Renames a label on every task and in labels.yml read at `version`, merging it into `newName` when `merge` is true
// and that is a label; returns {label, tasks}.
export const renameLabel = (name, version, newName, merge) =>
  request("POST", `${labelPath(name)}/rename`, { version, name: newName, merge });

// Takes a label off every task and out of labels.yml read at `version`; returns {name, tasks}.
export const deleteLabel = (name, version) => request("POST", `${labelPath(name)}/delete`, { version });

// Asks the server to open a label's local link (its index in labels.yml, read at `version`), as openLink does a
// task's; returns {opened}.
export const openLabelLink = (name, version, index, action) =>
  request("POST", `${labelPath(name)}/links/${index}/open`, { version, action });

// Returns {task, body, version}: one task with its Markdown, its body, and its file's version.
export const getTask = (id) => request("GET", `/api/tasks/${id}`);

// Creates a task at the end of the queue; returns {task}.
export const addTask = (fields) => request("POST", "/api/tasks", fields);

// Changes the given fields of a task; returns {task, changed}.
export const editTask = (id, fields) => request("PATCH", `/api/tasks/${id}`, fields);

// Asks the server to open a task's local link (its index in the task's file, read at `version`): "open" opens the
// file or folder itself, "folder" its folder with it selected; returns {opened}.
export const openLink = (id, version, index, action) =>
  request("POST", `/api/tasks/${id}/links/${index}/open`, { version, action });

// Adds one history entry; returns {task}.
export const logTask = (id, version, content) => request("POST", `/api/tasks/${id}/log`, { version, content });

// Closes a task as `status` ("done" or "canceled"), with the reason if any; returns {task}.
export const closeTask = (id, version, status, reason) =>
  request("POST", `/api/tasks/${id}/close`, reason ? { version, status, reason } : { version, status });

// Moves a task before another (an ID) or to the bottom (null); returns {task, from}.
export const moveTask = (id, version, before) => request("POST", `/api/tasks/${id}/move`, { version, before });

// Returns {notes}: the notes ({id, title, date, people, bucket, labels, tasks, links, archived, created}) that match
// the conditions of the notes' filter (see noteQuery), the latest date first (the larger ID first on a day).
export const getNotes = (filter) => {
  const query = noteQuery(filter);
  return request("GET", `/api/notes${query === "" ? "" : `?${query}`}`);
};

// Returns {note, body, version, body_html, tasks}: one note with its body, its file's version, its body as HTML, and
// its tasks ([{id, title, status}], the title and status null for a task without a file) in its order.
export const getNote = (id) => request("GET", `/api/notes/${id}`);

// Creates a note; returns {note}.
export const addNote = (fields) => request("POST", "/api/notes", fields);

// Changes the given fields of a note (each list whole); returns {note, changed}.
export const editNote = (id, fields) => request("PATCH", `/api/notes/${id}`, fields);

// Deletes a note read at `version`; returns {id}.
export const deleteNote = (id, version) => request("POST", `/api/notes/${id}/delete`, { version });

// Asks the server to open a note's local link (its index in the note's file, read at `version`), as openLink does a
// task's; returns {opened}.
export const openNoteLink = (id, version, index, action) =>
  request("POST", `/api/notes/${id}/links/${index}/open`, { version, action });
