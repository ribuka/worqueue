// Shows the links of a task or a label: to read (a web link as a link to a new tab, a local one with buttons that
// ask the server to open it), in a list or in a row (the filter bar's label links), and a task's to edit as rows
// of a location and a name.

// Whether `url` is a web link, as the server tells them apart (`http://` or `https://` in any case); any other link
// is a local path.
export function isWebLink(url) {
  const lower = url.toLowerCase();
  return lower.startsWith("http://") || lower.startsWith("https://");
}

// Fills `list` (a `ul`) with one item a link ([{url, title}]), or `なし` without any. `onOpen(index, action)` is
// called when a local link's 開く ("open") or フォルダを開く ("folder") is pressed. With `onRemove`, each item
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

// Returns the link to a new tab of a web link, showing its name (its location without one).
function webAnchor(link) {
  const anchor = document.createElement("a");
  anchor.href = link.url;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  anchor.textContent = link.title ?? link.url;
  return anchor;
}

// Returns one item of the links to read.
function linkItem(link, onOpen, onFolder) {
  const item = document.createElement("li");
  if (isWebLink(link.url)) {
    item.append(webAnchor(link));
    return item;
  }
  const name = document.createElement("span");
  name.className = "link-name";
  name.title = link.url;
  name.textContent = link.title ?? link.url;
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
