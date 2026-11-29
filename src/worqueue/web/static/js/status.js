// Knows the statuses of a task: which are open (in the queue) and which are closed, and how each is shown.

export const OPEN_STATUSES = ["todo", "doing", "waiting"];
export const CLOSED_STATUSES = ["done", "canceled"];
const MARKS = { done: "✓", canceled: "⊘" };

// Returns whether a status is a closed one (done or canceled).
export function isClosed(status) {
  return CLOSED_STATUSES.includes(status);
}

// Returns the text of a status: closed ones with their mark ("✓ done", "⊘ canceled"), others as they are.
export function statusText(status) {
  return Object.hasOwn(MARKS, status) ? `${MARKS[status]} ${status}` : status;
}
