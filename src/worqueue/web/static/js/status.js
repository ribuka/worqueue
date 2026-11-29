// Knows the statuses of a task: which are open (in the queue) and which are closed, and how each is shown.

export const OPEN_STATUSES = ["todo", "doing", "waiting"];
export const CLOSED_STATUSES = ["done", "canceled"];
const MARKS = { done: "✓", canceled: "⊘" };
// The word for how a closed task ended.
const CLOSED_NAMES = { done: "完了", canceled: "中止" };

// Returns whether a status is a closed one (done or canceled).
export function isClosed(status) {
  return CLOSED_STATUSES.includes(status);
}

// Returns the mark of a closed status ("✓" for done, "⊘" for canceled), or "" for an open one.
export function statusMark(status) {
  return MARKS[status] ?? "";
}

// Returns the word of a closed status ("完了" for done, "中止" for canceled), or "" for an open one.
export function closedName(status) {
  return CLOSED_NAMES[status] ?? "";
}

// Returns the text of a status: closed ones with their mark ("✓ done", "⊘ canceled"), others as they are.
export function statusText(status) {
  return isClosed(status) ? `${statusMark(status)} ${status}` : status;
}
