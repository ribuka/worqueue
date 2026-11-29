// The ⋯ menu of a task (on its row, its card, and the detail panel's heading), whose one item makes a new task
// from it.

// Returns a new ⋯ menu (`details.menu.task-menu`), wired by wireTaskMenu.
export function taskMenu(onBase) {
  const menu = document.createElement("details");
  menu.className = "menu task-menu";
  const summary = document.createElement("summary");
  summary.setAttribute("aria-label", "メニュー");
  summary.textContent = "⋯";
  const body = document.createElement("div");
  body.className = "menu-body";
  // Its item is a button without a list around it: a row is an `li`, which holds no other `li`.
  const button = document.createElement("button");
  button.type = "button";
  button.className = "menu-item";
  button.textContent = "このタスクをもとに作る";
  body.append(button);
  menu.append(summary, body);
  wireTaskMenu(menu, onBase);
  return menu;
}

// Wires a ⋯ menu: a click inside it never reaches the row or card around it, and このタスクをもとに作る closes it and
// runs `onBase()`.
export function wireTaskMenu(menu, onBase) {
  menu.addEventListener("click", (event) => event.stopPropagation());
  menu.querySelector(".menu-item").addEventListener("click", () => {
    menu.open = false;
    onBase();
  });
}
