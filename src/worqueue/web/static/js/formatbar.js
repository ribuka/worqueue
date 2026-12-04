// The format bar of the body field (`.format-bar` of index.html) and the editor's shortcuts: each button, menu item
// and key applies a format of formatting.js to the editor's selection (bodyeditor.js) in one edit that undo takes back.
// Also the body field's font size (小・中・大, kept in localStorage).

import { keymap } from "../vendor/codemirror.js";
import {
  indentLines,
  inListItems,
  insertLink,
  outdentLines,
  setBackgroundColor,
  setHeading,
  setTextColor,
  toggleBold,
  toggleCode,
  toggleItalic,
  toggleList,
  toggleQuote,
  toggleStrike,
  toggleUnderline,
} from "./formatting.js";
import { BACKGROUND_COLORS, TEXT_COLORS } from "./palette.js";

// The format of each button and item of `data-format`: a function of formatting.js, called as (text, from, to).
const FORMATS = {
  bold: toggleBold,
  italic: toggleItalic,
  underline: toggleUnderline,
  strike: toggleStrike,
  bullet: (text, from, to) => toggleList(text, from, to, "bullet"),
  number: (text, from, to) => toggleList(text, from, to, "number"),
  task: (text, from, to) => toggleList(text, from, to, "task"),
  outdent: outdentLines,
  indent: indentLines,
  quote: toggleQuote,
  code: toggleCode,
};

// The font sizes of the body field (`data-font-size` of the editor's host; app.css gives each its size), the first
// the default, and where the size chosen is kept.
const FONT_SIZES = ["small", "medium", "large"];
const FONT_SIZE_KEY = "worqueue.bodyFontSize";

// Returns the font size kept, or the default when it cannot be read or is not one of FONT_SIZES.
function keptFontSize() {
  try {
    const kept = localStorage.getItem(FONT_SIZE_KEY);
    return FONT_SIZES.includes(kept) ? kept : FONT_SIZES[0];
  } catch {
    return FONT_SIZES[0];
  }
}

// Keeps the font size chosen; one that cannot be kept lasts until the page is read again.
function keepFontSize(size) {
  try {
    localStorage.setItem(FONT_SIZE_KEY, size);
  } catch {
    // Kept for this page only.
  }
}

// Fills the color menu `grid` with a swatch of each of `colors` (palette.js), named `<kind>: <name>`.
function fillSwatches(grid, colors, kind) {
  for (const color of colors) {
    const swatch = document.createElement("button");
    swatch.type = "button";
    swatch.className = "color-swatch";
    swatch.dataset.color = color.light;
    swatch.style.background = `light-dark(${color.light}, ${color.dark})`;
    swatch.setAttribute("aria-label", `${kind}: ${color.name}`);
    swatch.title = `${kind}: ${color.name}`;
    grid.append(swatch);
  }
}

// Fills the format bar `bar` (an empty `.format-bar`) from the page's #format-bar-template and wires it to the body
// field `editor` (bodyeditor.js), whose element is `host`. Returns the bar's table button (`.format-table`), which
// bodytables.js wires.
export function createFormatBar(bar, editor, host) {
  bar.append(document.getElementById("format-bar-template").content.cloneNode(true));
  const menus = [...bar.querySelectorAll("details.menu")];
  const linkMenu = bar.querySelector(".format-link");
  const linkInput = linkMenu.querySelector("input");

  // Applies the format `format(text, from, to, ...values)` to the editor's selection, and focuses the editor.
  function apply(format, ...values) {
    const { from, to } = editor.selection;
    const change = format(editor.value, from, to, ...values);
    if (change !== null) {
      editor.replace(change.from, change.to, change.insert, { from: change.selectionFrom, to: change.selectionTo });
    }
    editor.focus();
  }

  // Indents or outdents the lines of the selection when they are a list's items; otherwise does nothing (and Tab
  // moves to the next field).
  function shiftItems(format) {
    const { from, to } = editor.selection;
    if (!inListItems(editor.value, from, to)) return false;
    apply(format);
    return true;
  }

  function insertTypedLink() {
    linkMenu.open = false;
    apply(insertLink, linkInput.value);
  }

  function setFontSize(size) {
    host.dataset.fontSize = size;
    for (const item of bar.querySelectorAll("[data-font-size]")) {
      item.setAttribute("aria-pressed", String(item.dataset.fontSize === size));
    }
    editor.view.requestMeasure();
  }

  if (/Mac|iPhone|iPad/.test(navigator.platform)) {
    for (const button of bar.querySelectorAll("[title*='Ctrl+']")) button.title = button.title.replace("Ctrl+", "⌘");
  }
  fillSwatches(bar.querySelector(".format-color .color-grid"), TEXT_COLORS, "文字色");
  fillSwatches(bar.querySelector(".format-background .color-grid"), BACKGROUND_COLORS, "背景色");
  setFontSize(keptFontSize());

  bar.addEventListener("click", (event) => {
    const target = event.target.closest("button");
    if (target === null || !bar.contains(target)) return;
    const menu = target.closest("details.menu");
    if (menu !== null) menu.open = false;
    const { format, heading, fontSize, color } = target.dataset;
    if (format !== undefined) apply(FORMATS[format]);
    else if (heading !== undefined) apply(setHeading, Number(heading));
    else if (color !== undefined) {
      const value = color === "" ? null : color;
      apply(menu.classList.contains("format-color") ? setTextColor : setBackgroundColor, value);
    } else if (fontSize !== undefined) {
      setFontSize(fontSize);
      keepFontSize(fontSize);
      editor.focus();
    } else if (menu === linkMenu) insertTypedLink();
  });
  // The URL typed is cleared once the menu has closed: the `toggle` event comes later than the opening, maybe after
  // the URL is typed.
  linkMenu.addEventListener("toggle", () => {
    if (linkMenu.open) linkInput.focus();
    else linkInput.value = "";
  });
  // Enter inserts the link instead of submitting the edit form.
  linkInput.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    insertTypedLink();
  });
  // A menu closed by Esc or a click outside gives the focus back to the editor when it had it.
  for (const menu of menus) {
    menu.addEventListener("toggle", () => {
      if (!menu.open && menu.contains(document.activeElement)) editor.focus();
    });
  }

  editor.addExtension(
    keymap.of([
      { key: "Mod-b", run: () => (apply(toggleBold), true), preventDefault: true },
      { key: "Mod-i", run: () => (apply(toggleItalic), true), preventDefault: true },
      { key: "Mod-u", run: () => (apply(toggleUnderline), true), preventDefault: true },
      { key: "Mod-k", run: () => ((linkMenu.open = true), true), preventDefault: true },
      { key: "Tab", run: () => shiftItems(indentLines) },
      { key: "Shift-Tab", run: () => shiftItems(outdentLines) },
    ]),
  );
  return bar.querySelector(".format-table");
}
