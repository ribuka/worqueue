// Shows the links of a task or a label: to read (a web link as a link to a new tab, a local one with icon buttons
// that ask the server to open it), in a list of one line a link or in a row (the filter bar's label links), and a
// task's to edit as rows of a location and a name.

import { svgElement } from "./svg.js";

// Whether `url` is a web link, as the server tells them apart (`http://` or `https://` in any case); any other link
// is a local path.
export function isWebLink(url) {
  const lower = url.toLowerCase();
  return lower.startsWith("http://") || lower.startsWith("https://");
}

// Fills `list` (a `ul`) with one item a link ([{url, title}]), or `なし` without any. `onOpen(index, action)` is
// called when a local link's icon button 開く ("open") or フォルダを開く ("folder") is pressed. With `onRemove`, each item
// ends with 外す, which calls `onRemove(index)`.
export function showLinks(list, links, onOpen, onRemove = null) {
  if (links.length === 0) {
    const none = document.createElement("li");
    none.textContent = "なし";
    list.replaceChildren(none);
    return;
  }
  list.replaceChildren(
    ...links.map((link, index) => {
      const item = linkItem(link, () => onOpen(index, "open"), () => onOpen(index, "folder"));
      if (onRemove !== null) item.append(button("link-remove", "外す", () => onRemove(index)));
      return item;
    }),
  );
}

// Returns the links ([{url, title}]) to show in a row: a web link as a link to a new tab, a local one as a button
// of its name (its location without one) that calls `onOpen(index, "open")`, followed by a small フォルダ button
// that calls `onOpen(index, "folder")`.
export function inlineLinks(links, onOpen) {
  return links.map((link, index) => {
    const item = document.createElement("span");
    item.className = "inline-link";
    if (isWebLink(link.url)) {
      item.append(webAnchor(link));
      return item;
    }
    const open = button("link-open", link.title ?? link.url, () => onOpen(index, "open"));
    open.title = link.url;
    item.append(open, button("link-folder", "フォルダ", () => onOpen(index, "folder")));
    return item;
  });
}

// Returns the link to a new tab of a web link, showing its name (its location without one), with its full text
// on hover.
function webAnchor(link) {
  const anchor = document.createElement("a");
  anchor.href = link.url;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  anchor.textContent = link.title ?? link.url;
  anchor.title = fullText(link);
  return anchor;
}

// The full text of a link shown on hover: its location, after its name on a line of its own when it has one.
function fullText(link) {
  return link.title ? `${link.title}\n${link.url}` : link.url;
}

// The icons of a local link's buttons (in a 16 by 16 box): a document with its top right corner folded, a folder.
const DOCUMENT_ICON = ["M4 1.5h5l3 3v10H4z", "M9 1.5v3h3"];
const FOLDER_ICON = ["M1.5 4a1 1 0 0 1 1-1h3.5l1.5 1.5h6a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z"];

// Returns one item of the links to read: its text on one line (cut with … when too long), and for a local link the
// icon buttons 開く and フォルダを開く right after it.
function linkItem(link, onOpen, onFolder) {
  const item = document.createElement("li");
  if (isWebLink(link.url)) {
    item.append(webAnchor(link));
    return item;
  }
  const name = document.createElement("span");
  name.className = "link-name";
  name.title = fullText(link);
  name.textContent = link.title ?? link.url;
  item.append(
    name,
    iconButton("link-open", "開く", DOCUMENT_ICON, onOpen),
    iconButton("link-folder", "フォルダを開く", FOLDER_ICON, onFolder),
  );
  return item;
}

// Returns a button of `className` without text that calls `onClick`: an icon drawn by the paths `paths`, named by
// `name` (its accessible name and its text on hover).
function iconButton(className, name, paths, onClick) {
  const element = button(`icon-button ${className}`, "", onClick);
  element.setAttribute("aria-label", name);
  element.title = name;
  const svg = svgElement("svg", ICON_ATTRIBUTES);
  svg.append(...paths.map((d) => svgElement("path", { d })));
  element.append(svg);
  return element;
}

// The attributes of an icon's svg (as those of the icons in index.html): lines of the text's color, its size set
// by the CSS.
const ICON_ATTRIBUTES = {
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  "stroke-width": "1.5",
  "stroke-linecap": "round",
  "stroke-linejoin": "round",
  "aria-hidden": "true",
};

// Returns a button of `className` that calls `onClick`.
function button(className, text, onClick) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = text;
  element.addEventListener("click", onClick);
  return element;
}

// Wires the links field of the edit form: `list` (a `ul`) holds a row a link, and `addButton` adds an empty row;
// `onRemove()` is called after a row is removed by its 削除. Returns {reset(links), values()}: values() is the links
// of the rows with a location, each {url, title} stripped, an empty name as null.
export function createLinkRows(list, addButton, onRemove) {
  function addRow(link) {
    const row = document.createElement("li");
    row.className = "link-row";
    const url = input("link-url", "場所（URL か絶対パス）", link.url);
    const title = input("link-title", "表示名（任意）", link.title ?? "");
    const remove = () => {
      row.remove();
      onRemove();
    };
    row.append(url, title, button("link-remove", "削除", remove));
    list.append(row);
    return url;
  }

  addButton.addEventListener("click", () => addRow({ url: "", title: null }).focus());

  return {
    reset(links) {
      list.replaceChildren();
      for (const link of links) addRow(link);
    },
    values: () =>
      [...list.querySelectorAll(".link-row")]
        .map((row) => ({
          url: row.querySelector(".link-url").value.trim(),
          title: row.querySelector(".link-title").value.trim() || null,
        }))
        .filter((link) => link.url !== ""),
  };
}

// Returns a text input of `className` with `placeholder` (also its accessible name) and `value`.
function input(className, placeholder, value) {
  const element = document.createElement("input");
  element.className = className;
  element.placeholder = placeholder;
  element.setAttribute("aria-label", placeholder);
  element.value = value;
  return element;
}
