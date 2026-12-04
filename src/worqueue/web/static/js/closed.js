// Draws one page of the closed tasks as the rows of the list (the largest ID first; no drags or suggestions, as
// closed tasks have no place in the queue) and the pager of the pages of the closed tasks below them.

import { taskRow } from "./queue.js";

// Wires the list's rows and its pager (`pager`: see createPager) once and returns {render(closed)}: `closed` is one
// page of GET /api/closed ({tasks, total, page, per_page}). `onPage(page)` runs on 前へ or 次へ with the page to
// show; `onOpen`, `onLabel`, and `onBase` as taskRow says.
export function createClosedList(list, pager, { onPage, ...handlers }) {
  const pages = createPager(pager, onPage);

  function render(closed) {
    list.replaceChildren(...closed.tasks.map((task) => taskRow(task, handlers)));
    pages.render(closed);
  }

  return { render };
}

// Wires a pager of the closed tasks (`pager`, with .pager-prev, .pager-range, and .pager-next) once and returns
// {render(closed)}: `closed` is one page of GET /api/closed ({tasks, total, page, per_page}); the pager shows only
// when there is more than one page. `onPage(page)` runs on 前へ or 次へ with the page to show.
export function createPager(pager, onPage) {
  let current = { tasks: [], total: 0, page: 1, per_page: 1 };
  const prev = pager.querySelector(".pager-prev");
  const next = pager.querySelector(".pager-next");
  const lastPage = () => Math.max(1, Math.ceil(current.total / current.per_page));
  prev.addEventListener("click", () => onPage(Math.min(current.page - 1, lastPage())));
  next.addEventListener("click", () => onPage(current.page + 1));

  function render(closed) {
    current = closed;
    pager.hidden = closed.total <= closed.per_page;
    prev.disabled = closed.page <= 1;
    next.disabled = closed.page >= lastPage();
    pager.querySelector(".pager-range").textContent = rangeText(closed);
  }

  return { render };
}

// Returns the text of the rows a page holds, e.g. "101–150 / 全 150 件" ("全 150 件" for a page past the last).
function rangeText({ tasks, total, page, per_page: perPage }) {
  if (tasks.length === 0) return `全 ${total} 件`;
  const from = (page - 1) * perPage + 1;
  return `${from}–${from + tasks.length - 1} / 全 ${total} 件`;
}
