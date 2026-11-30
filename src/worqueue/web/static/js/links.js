// Shows the links of a task or a label: to read (each after an icon of its kind; a web link as a link to a new tab,
// a local one with icon buttons that ask the server to open it), in a list of one line a link or in a row (the
// filter bar's label links), and a task's to edit as rows of a location and a name.

import { svgElement } from "./svg.js";

// Whether `url` is a web link, as the server tells them apart (`http://` or `https://` in any case); any other link
// is a local path.
export function isWebLink(url) {
  const lower = url.toLowerCase();
  return lower.startsWith("http://") || lower.startsWith("https://");
}

// The kinds of the local files, by the extensions (in lower case) they have.
const FILE_KINDS = new Map(
  Object.entries({
    powerpoint: ["ppt", "pptx", "pptm", "pps", "ppsx", "pot", "potx"],
    excel: ["xls", "xlsx", "xlsm", "xlsb", "xlt", "xltx", "csv"],
    word: ["doc", "docx", "docm", "dot", "dotx", "rtf"],
    pdf: ["pdf"],
    image: ["png", "jpg", "jpeg", "gif", "bmp", "svg", "webp", "tif", "tiff", "ico", "heic"],
    text: ["txt", "md", "markdown", "log"],
    archive: ["zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz"],
    video: ["mp4", "mov", "avi", "mkv", "wmv", "webm", "m4v"],
    audio: ["mp3", "wav", "m4a", "aac", "flac", "ogg", "wma"],
  }).flatMap(([kind, extensions]) => extensions.map((extension) => [extension, kind])),
);

// Returns the kind of the link at `url`, from the text alone (neither the disk nor the network is looked at): `box`
// (a web link to box.com or a host under it), `web` (any other web link), `folder` (a local path without an
// extension), a kind of FILE_KINDS by its extension, or `file` (any other extension).
export function linkKind(url) {
  if (isWebLink(url)) return isBox(url) ? "box" : "web";
  const extension = extensionOf(url);
  if (extension === null) return "folder";
  return FILE_KINDS.get(extension) ?? "file";
}

// Whether the web link `url` is to box.com or a host under it (`app.box.com`, `<company>.app.box.com`).
function isBox(url) {
  try {
    const host = new URL(url).hostname;
    return host === "box.com" || host.endsWith(".box.com");
  } catch {
    return false;
  }
}

// Returns the extension (in lower case) of the local path `url`: after the last `.` of its last name, 1 to 8 ASCII
// letters or digits, the `.` not first; or null without one (a path ending in `\` or `/` has none). Windows's
// extensions are letters and digits, and after a dot with spaces or signs is part of a folder's name.
function extensionOf(url) {
  const name = url.slice(Math.max(url.lastIndexOf("\\"), url.lastIndexOf("/")) + 1);
  const dot = name.lastIndexOf(".");
  if (dot <= 0) return null;
  const extension = name.slice(dot + 1);
  return /^[A-Za-z0-9]{1,8}$/.test(extension) ? extension.toLowerCase() : null;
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

// Returns the links ([{url, title}]) to show in a row, each after the icon of its kind: a web link as a link to a
// new tab, a local one as a button of its name (its location without one) that calls `onOpen(index, "open")`,
// followed by a small フォルダ button that calls `onOpen(index, "folder")`.
export function inlineLinks(links, onOpen) {
  return links.map((link, index) => {
    const item = document.createElement("span");
    item.className = "inline-link";
    item.append(kindIcon(linkKind(link.url)));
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

// The icons (the paths of each, in a 16 by 16 box) of the kinds of links (see linkKind): what a link is. A file's
// are a document with its top right corner folded, most with a mark of their kind on it.
const DOCUMENT = ["M4 1.5h5l3 3v10H4z", "M9 1.5v3h3"];
const KIND_ICONS = {
  web: [
    "M14.5 8a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0z",
    "M1.5 8h13",
    "M8 1.5c-2.5 2.5-2.5 10.5 0 13",
    "M8 1.5c2.5 2.5 2.5 10.5 0 13",
  ],
  box: ["M8 1.5l6 3v7l-6 3-6-3v-7z", "M2 4.5l6 3 6-3", "M8 7.5v7"],
  folder: ["M1.5 4a1 1 0 0 1 1-1h3.5l1.5 1.5h6a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1z"],
  file: DOCUMENT,
  powerpoint: [...DOCUMENT, "M6 7.5h4v3.5H6z"],
  excel: [...DOCUMENT, "M6 7.5h4v5H6z", "M6 10h4", "M8 7.5v5"],
  word: [...DOCUMENT, "M5.75 8l1 4.5 1.25-3 1.25 3 1-4.5"],
  pdf: [...DOCUMENT, "M6.5 12.5v-5h1.5a1.5 1.5 0 0 1 0 3H6.5"],
  text: [...DOCUMENT, "M6 8h4", "M6 10h4", "M6 12h2.5"],
  archive: [...DOCUMENT, "M7 3v1", "M7 5.5v1", "M7 8v1", "M6.25 10.5h1.5v2h-1.5z"],
  image: [
    "M2.5 2.5h11a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z",
    "M7 6a1.25 1.25 0 1 1-2.5 0 1.25 1.25 0 0 1 2.5 0z",
    "M14.5 11l-4-4-7 6.5",
  ],
  video: ["M2.5 3h11a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z", "M6.5 6v4l3.5-2z"],
  audio: [
    "M6 12V3.5l7-1.5v8.5",
    "M6 12a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z",
    "M13 10.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z",
  ],
};

// The icons of a local link's buttons: what they do, unlike the kinds' icons before the text. 開く is an arrow out
// of a box; フォルダを開く is a folder with a magnifier (shows where the link is).
const OPEN_ICON = ["M9 2.5h4.5V7", "M13.5 2.5l-6 6", "M11.5 9.5v3a1 1 0 0 1-1 1h-7a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1h3"];
const REVEAL_ICON = [
  "M7 13H2.5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h3.5l1.5 1.5h6a1 1 0 0 1 1 1V8",
  "M13.5 11.5a2 2 0 1 1-4 0 2 2 0 0 1 4 0z",
  "M13 13l1.5 1.5",
];

// Returns the icon of the kind `kind` (see linkKind), colored by the CSS by its kind and hidden from assistive
// technology (the text after it names the link).
function kindIcon(kind) {
  const element = document.createElement("span");
  element.className = `link-kind link-kind-${kind}`;
  element.dataset.kind = kind;
  element.setAttribute("aria-hidden", "true");
  element.append(icon(KIND_ICONS[kind]));
  return element;
}

// Returns one item of the links to read: the icon of its kind, its text on one line (cut with … when too long), and
// for a local link the icon buttons 開く and フォルダを開く right after it.
function linkItem(link, onOpen, onFolder) {
  const item = document.createElement("li");
  item.append(kindIcon(linkKind(link.url)));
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
    iconButton("link-open", "開く", OPEN_ICON, onOpen),
    iconButton("link-folder", "フォルダを開く", REVEAL_ICON, onFolder),
  );
  return item;
}

// Returns a button of `className` without text that calls `onClick`: an icon drawn by the paths `paths`, named by
// `name` (its accessible name and its text on hover).
function iconButton(className, name, paths, onClick) {
  const element = button(`icon-button ${className}`, "", onClick);
  element.setAttribute("aria-label", name);
  element.title = name;
  element.append(icon(paths));
  return element;
}

// Returns the svg of an icon drawn by the paths `paths`.
function icon(paths) {
  const svg = svgElement("svg", ICON_ATTRIBUTES);
  svg.append(...paths.map((d) => svgElement("path", { d })));
  return svg;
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
