// Shows the reorder suggestions of GET /api/suggest: their reasons in the words of `wq suggest`, looked up by task,
// as the line of a row or a card.

// Returns one reason as text: the words of the REASON column of `wq suggest`. `due` is the task's due date
// (YYYY-MM-DD), shown for a due_soon reason. A kind it does not know is shown as it is.
export function reasonText(reason, due) {
  switch (reason.kind) {
    case "due_soon":
      if (reason.days_left > 0) return `期限まで ${reason.days_left} 日（${due}）`;
      if (reason.days_left === 0) return `期限は今日（${due}）`;
      return `期限を ${-reason.days_left} 日過ぎた（${due}）`;
    case "unblocked":
      return "着手できる（依存先がすべて done）";
    case "stale":
      return `追記が ${reason.days} 日ない（${reason.since} から）`;
    case "blocking":
      return `上の ${reason.blocked_ids.join(", ")} が待っている`;
    default:
      return reason.kind;
  }
}

// Returns the line of a task's suggestions, e.g. "指摘: 期限まで 2 日（2026-12-01） · 着手できる（…）", or null
// when it has none. `reasons` is a Map of reasonsById.
export function suggestText(task, reasons) {
  const found = reasons.get(task.id);
  if (found === undefined) return null;
  return `指摘: ${found.map((reason) => reasonText(reason, task.due)).join(" · ")}`;
}

// Returns the element of a suggestion line (of suggestText) with the class `className`.
export function suggestLine(className, text) {
  const div = document.createElement("div");
  div.className = className;
  div.textContent = text;
  return div;
}

// Returns a Map from task ID to its reasons, from the answer of GET /api/suggest.
export function reasonsById(answer) {
  return new Map(answer.suggestions.map((suggestion) => [suggestion.task.id, suggestion.reasons]));
}
