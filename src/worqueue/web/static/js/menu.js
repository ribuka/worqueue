// Closes the open drop-down menus (`details.menu`) on a click outside them or on Esc.

// Wires the closing once for the whole page. The click is caught on its way down, so a click whose handler stops
// it (such as that of a chip or a ⋯ menu inside a row) still closes the other menus.
export function closeMenusOutside() {
  const openMenus = () => document.querySelectorAll("details.menu[open]");
  document.addEventListener(
    "click",
    (event) => {
      // The path as dispatched: a click that redraws the menu's items is still inside it.
      const path = event.composedPath();
      for (const menu of openMenus()) if (!path.includes(menu)) menu.open = false;
    },
    true,
  );
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    for (const menu of openMenus()) menu.open = false;
  });
}
