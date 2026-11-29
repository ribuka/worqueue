// Shows a task's links in the detail panel: to read (a web link as a link to a new tab, a local one with buttons
// that ask the server to open it) and to edit as rows of a location and a name.

// Whether `url` is a web link, as the server tells them apart (`http://` or `https://` in any case); any other link
// is a local path.
export function isWebLink(url) {
  const lower = url.toLowerCase();
  return lower.startsWith("http://") || lower.startsWith("https://");
}

// Fills `list` (a `ul`) with one item a link ([{url, title}]), or `なし` without any. `onOpen(index, action)` is
// called when a local link's 開く ("open") or フォルダを開く ("folder") is pressed.
export function showLinks(list, links, onOpen) {
  if (links.length === 0) {
    const none = document.createElement("li");
    none.textContent = "なし";
    list.replaceChildren(none);
    return;
  }
  list.replaceChildren(
    ...links.map((link, index) => linkItem(link, () => onOpen(index, "open"), () => onOpen(index, "folder"))),
  );
}

// Returns one item of the links to read.
function linkItem(link, onOpen, onFolder) {
  const item = document.createElement("li");
  const text = link.title ?? link.url;
  if (isWebLink(link.url)) {
    const anchor = document.createElement("a");
    anchor.href = link.url;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.textContent = text;
    item.append(anchor);
    return item;
  }
  const name = document.createElement("span");
  name.className = "link-name";
  name.title = link.url;
  name.textContent = text;
  item.append(name, button("link-open", "開く", onOpen), button("link-folder", "フォルダを開く", onFolder));
  return item;
}

// Returns a button of `className` that calls `onClick`.
function button(className, text, onClick) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = text;
  element.addEventListener("click", onClick);
  return element;
}

// Wires the links field of the edit form: `list` (a `ul`) holds a row a link, and `addButton` adds an empty row.
// Returns {reset(links), values()}: values() is the links of the rows with a location, each {url, title} stripped,
// an empty name as null.
export function createLinkRows(list, addButton) {
  function addRow(link) {
    const row = document.createElement("li");
    row.className = "link-row";
    const url = input("link-url", "場所（URL か絶対パス）", link.url);
    const title = input("link-title", "表示名（任意）", link.title ?? "");
    row.append(url, title, button("link-remove", "削除", () => row.remove()));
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
