// The panels that the label chips and the bucket of the detail panel open: the links of the label or the bucket to
// open, its notes, and the way to edit it.

import { getBuckets, getLabels, openBucketLink, openLabelLink } from "./api.js";
import { notesOfHash, settingsHash } from "./filter.js";
import { labelChip, paintChip, withLabelColors } from "./labels.js";
import { showLinks } from "./links.js";

// What differs by the kind of the panel: how its name is shown (`name(name)` the node of the head, `paint(summary,
// name)` the summary that opens it), what it is called (`noun`), how its items are read (`read()`: {items, version}),
// and how a local link is opened (`open(name, version, index, action)`).
const KINDS = {
  label: {
    noun: "ラベル",
    name: labelChip,
    paint: (summary, name) => {
      paintChip(summary, name);
      summary.textContent = name;
    },
    read: async () => {
      const { labels, version } = await withLabelColors(getLabels());
      return { items: labels, version };
    },
    open: openLabelLink,
  },
  bucket: {
    noun: "バケット",
    name: (name) => name,
    paint: (summary, name) => {
      summary.className = "bucket-chip";
      summary.textContent = name;
    },
    read: async () => {
      const { buckets, version } = await getBuckets();
      return { items: buckets, version };
    },
    open: openBucketLink,
  },
};

// Wires the panel of `kind` ("label" or "bucket"; `<div id="<kind>-panel" class="menu-body">`, made here) and returns
// {menu(name)}: the menu of `name` for the reading mode of the detail panel, a `details.menu.<kind>-menu` whose summary
// shows the name, so that it closes as the menus do (menu.js). Opening one reads its items again and puts the panel
// under it: `<name> のリンク`, its links to open (no 外す; なし without any), この<noun>のメモ（<m> 件）, a link to the
// notes with it (only when a note has it), and この<noun>を編集, a link to the settings with its editor open. Opening a
// local link writes nothing, so the page is not read again (that would close the panel). `showError(message)` shows a
// failed read or open (null hides the error after an open).
export function createLinkPanel(kind, showError) {
  const { noun, name: nameOf, paint, read, open } = KINDS[kind];
  const panel = document.createElement("div");
  panel.id = `${kind}-panel`;
  panel.className = "menu-body";
  // Counts the opens: a read answered after a later open is dropped.
  let opens = 0;

  // Returns a link of the panel of `className` to `href` with `text`, which closes `menu`.
  function link(menu, className, href, text) {
    const a = document.createElement("a");
    a.className = className;
    a.href = href;
    a.textContent = text;
    a.addEventListener("click", () => {
      menu.open = false;
    });
    return a;
  }

  async function show(name, menu) {
    const mine = ++opens;
    const head = document.createElement("p");
    head.className = `${kind}-panel-head`;
    head.append(nameOf(name), " のリンク");
    const list = document.createElement("ul");
    list.className = "links";
    const notes = link(menu, `${kind}-panel-notes`, notesOfHash(kind, name), "");
    notes.hidden = true;
    const edit = link(menu, `${kind}-panel-edit`, settingsHash({ kind, name }), `この${noun}を編集`);
    panel.replaceChildren(head, list, notes, edit);
    menu.append(panel);
    const { items, version } = await read();
    if (mine !== opens) return;
    const item = items.find((i) => i.name === name);
    showLinks(list, item?.links ?? [], (index, action) =>
      open(name, version, index, action).then(
        () => showError(null),
        (error) => showError(error.message),
      ),
    );
    const noteCount = item?.note_count ?? 0;
    notes.textContent = `この${noun}のメモ（${noteCount} 件）`;
    notes.hidden = noteCount === 0;
  }

  return {
    menu(name) {
      const menu = document.createElement("details");
      menu.className = `menu ${kind}-menu`;
      const summary = document.createElement("summary");
      paint(summary, name);
      menu.append(summary);
      menu.addEventListener("toggle", () => {
        if (menu.open) show(name, menu).catch((error) => showError(error.message));
      });
      return menu;
    },
  };
}
