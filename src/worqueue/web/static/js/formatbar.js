// The format bars (`.format-bar` of index.html) and their shortcuts: each button, menu item and key applies a format of
// formatting.js to the selection of its target in one edit that undo takes back. The body field's bar targets its
// editor (bodyeditor.js) and also sets its font size (小・中・大, kept in localStorage); the table dialog's bar
// (tabledialog.js) targets the cell focused last, with the formats a table's cell can hold.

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

// Whether the keys' modifier is ⌘ (a Mac), not Ctrl.
const MAC = /Mac|iPhone|iPad/.test(navigator.platform);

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

// The parts of #format-bar-template that another bar's template can take, each by the name its place
// (`<span class="format-from" data-from="<name>">`) gives.
const SHARED_PARTS = {
  bold: '[data-format="bold"]',
  italic: '[data-format="italic"]',
  underline: '[data-format="underline"]',
  strike: '[data-format="strike"]',
  color: ".format-color",
  background: ".format-background",
  link: ".format-link",
};

// Replaces each place (`.format-from`) in `bar` with a copy of the part of #format-bar-template it names. Throws an
// Error for a place that names no part, so that a mistake in a template does not silently lose a button.
function putSharedParts(bar) {
  const shared = document.getElementById("format-bar-template").content;
  for (const place of bar.querySelectorAll(".format-from")) {
    const name = place.dataset.from;
    const part = Object.hasOwn(SHARED_PARTS, name) ? shared.querySelector(SHARED_PARTS[name]) : null;
    if (part === null) throw new Error(`#format-bar-template has no part for .format-from "${name}"`);
    place.replaceWith(part.cloneNode(true));
  }
}

// Fills the format bar `bar` (an empty `.format-bar`) from the page's template of ID `template`: the parts it takes
// from #format-bar-template, its buttons' titles for the platform's keys, and its color menus' swatches.
function fillFormatBar(bar, template) {
  bar.append(document.getElementById(template).content.cloneNode(true));
  putSharedParts(bar);
  if (MAC) {
    for (const button of bar.querySelectorAll("[title*='Ctrl+']")) button.title = button.title.replace("Ctrl+", "⌘");
  }
  fillSwatches(bar.querySelector(".format-color .color-grid"), TEXT_COLORS, "文字色");
  fillSwatches(bar.querySelector(".format-background .color-grid"), BACKGROUND_COLORS, "背景色");
}

// Wires the buttons, the menus and the link's input of the format bar `bar` (filled by fillFormatBar) to the target
// that `target()` returns: an object with `value`, `selection` ({from, to}), `replace(from, to, text, selection)` and
// `focus()`, as the editor of bodyeditor.js. Returns {apply(format, ...values), openLink()}: apply applies the format
// `format(text, from, to, ...values)` to the target's selection and focuses the target; openLink opens the link's menu.
function wireFormatBar(bar, target) {
  const menus = [...bar.querySelectorAll("details.menu")];
  const linkMenu = bar.querySelector(".format-link");
  const linkInput = linkMenu.querySelector("input");

  function apply(format, ...values) {
    const edited = target();
    const { from, to } = edited.selection;
    const change = format(edited.value, from, to, ...values);
    if (change !== null) {
      edited.replace(change.from, change.to, change.insert, { from: change.selectionFrom, to: change.selectionTo });
    }
    edited.focus();
  }

  function insertTypedLink() {
    linkMenu.open = false;
    apply(insertLink, linkInput.value);
  }

  bar.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (button === null || !bar.contains(button)) return;
    const menu = button.closest("details.menu");
    if (menu !== null) menu.open = false;
    const { format, heading, color } = button.dataset;
    if (format !== undefined) apply(FORMATS[format]);
    else if (heading !== undefined) apply(setHeading, Number(heading));
    else if (color !== undefined) {
      const value = color === "" ? null : color;
      apply(menu.classList.contains("format-color") ? setTextColor : setBackgroundColor, value);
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
  // A menu closed by Esc or a click outside gives the focus back to the target when it had it.
  for (const menu of menus) {
    menu.addEventListener("toggle", () => {
      if (!menu.open && menu.contains(document.activeElement)) target().focus();
    });
  }
  return {
    apply,
    openLink() {
      linkMenu.open = true;
    },
  };
}

// Fills the format bar `bar` (an empty `.format-bar`) from the page's #format-bar-template and wires it to the body
// field `editor` (bodyeditor.js), whose element is `host`. Returns the bar's table button (`.format-table`), which
// bodytables.js wires.
export function createFormatBar(bar, editor, host) {
  fillFormatBar(bar, "format-bar-template");
  const { apply, openLink } = wireFormatBar(bar, () => editor);

  // Indents or outdents the lines of the selection when they are a list's items; otherwise does nothing (and Tab
  // moves to the next field).
  function shiftItems(format) {
    const { from, to } = editor.selection;
    if (!inListItems(editor.value, from, to)) return false;
    apply(format);
    return true;
  }

  function setFontSize(size) {
    host.dataset.fontSize = size;
    for (const item of bar.querySelectorAll("[data-font-size]")) {
      item.setAttribute("aria-pressed", String(item.dataset.fontSize === size));
    }
    editor.view.requestMeasure();
  }

  setFontSize(keptFontSize());
  // The items of the font size (their menu is closed by wireFormatBar's handler).
  bar.addEventListener("click", (event) => {
    const item = event.target.closest("[data-font-size]");
    if (item === null || !bar.contains(item)) return;
    setFontSize(item.dataset.fontSize);
    keepFontSize(item.dataset.fontSize);
    editor.focus();
  });

  editor.addExtension(
    keymap.of([
      { key: "Mod-b", run: () => (apply(toggleBold), true), preventDefault: true },
      { key: "Mod-i", run: () => (apply(toggleItalic), true), preventDefault: true },
      { key: "Mod-u", run: () => (apply(toggleUnderline), true), preventDefault: true },
      { key: "Mod-k", run: () => (openLink(), true), preventDefault: true },
      { key: "Tab", run: () => shiftItems(indentLines) },
      { key: "Shift-Tab", run: () => shiftItems(outdentLines) },
    ]),
  );
  return bar.querySelector(".format-table");
}

// A table's cell (a textarea) as the target of a format bar (see wireFormatBar). `replace` selects the characters and
// types the text over them, so that the browser's undo takes the change back at once and the cell's `input` event
// updates the table; where the browser cannot type it (execCommand returns false), the text is put and the `input`
// event sent without the undo.
function cellTarget(field) {
  return {
    get value() {
      return field.value;
    },
    get selection() {
      return { from: field.selectionStart, to: field.selectionEnd };
    },
    replace(from, to, text, selection) {
      field.focus();
      field.setSelectionRange(from, to);
      if (!document.execCommand("insertText", false, text)) {
        field.setRangeText(text, from, to);
        field.dispatchEvent(new Event("input", { bubbles: true }));
      }
      field.setSelectionRange(selection.from, selection.to);
    },
    focus() {
      field.focus();
    },
  };
}

// The formats of the cell's shortcuts with the platform's modifier (Ctrl, ⌘ on a Mac), by the key.
const CELL_KEYS = { b: toggleBold, i: toggleItalic, u: toggleUnderline };

// Fills the format bar `bar` (an empty `.format-bar`) from the page's #table-format-bar-template and wires it to the
// table's cell (a textarea) that `cell()` returns. Returns the handler of a cell's `keydown`: Ctrl+B, Ctrl+I and
// Ctrl+U (⌘ on a Mac) apply their formats and Ctrl+K opens the link's menu, without the browser's own action.
export function createCellFormatBar(bar, cell) {
  fillFormatBar(bar, "table-format-bar-template");
  // The link's menu is not at the right end of this bar, so it opens to the right.
  bar.querySelector(".format-link").classList.remove("format-menu-end");
  const { apply, openLink } = wireFormatBar(bar, () => cellTarget(cell()));
  return (event) => {
    const modifier = MAC ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (!modifier || event.altKey || event.shiftKey || event.isComposing) return;
    const key = event.key.toLowerCase();
    if (key === "k") openLink();
    else if (Object.hasOwn(CELL_KEYS, key)) apply(CELL_KEYS[key]);
    else return;
    event.preventDefault();
  };
}
