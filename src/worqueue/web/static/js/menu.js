// Closes the open drop-down menus (`details.menu`) on a click outside them or on Esc.

// Wires the closing once for the whole page.
export function closeMenusOutside() {
  const openMenus = () => document.querySelectorAll("details.menu[open]");
  document.addEventListener("click", (event) => {
    // The path as dispatched: a click that redraws the menu's items is still inside it.
    const path = event.composedPath();
    for (const menu of openMenus()) if (!path.includes(menu)) menu.open = false;
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    for (const menu of openMenus()) menu.open = false;
  });
}
