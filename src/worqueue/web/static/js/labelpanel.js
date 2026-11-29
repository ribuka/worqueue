// The label panel that the label chips of the detail panel open: the label's links to open and the way to edit it.

import { settingsHash } from "./filter.js";
import { labelChip, paintChip, rememberLabelColors } from "./labels.js";
import { showLinks } from "./links.js";

// Wires the label panel (`<div id="label-panel" class="menu-body">`, made here) and returns {chips(names)}: the
// chips of `names` for the reading mode of the detail panel, each a `details.menu` whose summary is the chip, so
// that it closes as the menus do (menu.js). Opening one puts the panel under it: `<chip> のリンク`, the label's
// links to open (no 外す; なし without any), and このラベルを編集, a link to the settings with its editor open.
// `load()` reads GET /api/labels ({labels, version}) each time a chip opens; `onOpen(name, version, index,
// action)` opens a local link; `onError(error)` shows a failed read.
export function createLabelPanel({ load, onOpen, onError }) {
  const panel = document.createElement("div");
  panel.id = "label-panel";
  panel.className = "menu-body";
  // Counts the opens: a read answered after a later open is dropped.
  let opens = 0;

  async function show(name, menu) {
    const mine = ++opens;
    const head = document.createElement("p");
    head.className = "label-panel-head";
    head.append(labelChip(name), " のリンク");
    const list = document.createElement("ul");
    list.className = "links";
    const edit = document.createElement("a");
    edit.className = "label-panel-edit";
    edit.href = settingsHash(name);
    edit.textContent = "このラベルを編集";
    edit.addEventListener("click", () => {
      menu.open = false;
    });
    panel.replaceChildren(head, list, edit);
    menu.append(panel);
    const { labels, version } = await load();
    if (mine !== opens) return;
    rememberLabelColors(labels);
    const links = labels.find((label) => label.name === name)?.links ?? [];
    showLinks(list, links, (index, action) => onOpen(name, version, index, action));
  }

  function chip(name) {
    const menu = document.createElement("details");
    menu.className = "menu label-menu";
    const summary = document.createElement("summary");
    paintChip(summary, name);
    summary.textContent = name;
    menu.append(summary);
    menu.addEventListener("toggle", () => {
      if (menu.open) show(name, menu).catch(onError);
    });
    return menu;
  }

  return {
    chips(names) {
      const span = document.createElement("span");
      span.className = "labels";
      span.append(...names.map(chip));
      return span;
    },
  };
}
