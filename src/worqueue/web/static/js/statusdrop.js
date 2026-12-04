// Turns a drop of a card on a status column of the board (or on a cell of a status in a lane) into a write: a move
// in the queue within the column, a status change between the open columns or out of the closed one (reopening), or
// done.

import { moveTarget } from "./queue.js";
import { isClosed } from "./status.js";

// The `data-status` of the column of the closed tasks.
export const CLOSED = "closed";

// Returns the write for a drop of task `draggedId` on the column of `status` (an open status or "closed") at
// `place`, or null for none: {kind: "move", before}, {kind: "status", status}, or {kind: "done"}.
// `board` is {tasks, shown, closed}: the queue from the top, those of it shown, and the closed tasks shown. Within a
// column, the cards shown are the column's (see moveTarget).
export function dropAction(board, draggedId, status, place) {
  const dragged = [...board.tasks, ...board.closed].find((t) => t.id === draggedId);
  if (dragged === undefined) return null;
  if (status === CLOSED) return isClosed(dragged.status) ? null : { kind: "done" };
  if (dragged.status !== status) return { kind: "status", status };
  const column = board.shown.filter((t) => t.status === status);
  const before = moveTarget(column, board.tasks, draggedId, place);
  return before === undefined ? null : { kind: "move", before };
}
