// The live preview of the body field (bodyeditor.js): on each line without the cursor or a selection, the marks of
// Markdown and the formats' tags are hidden and their text shown in its format (bold, italic, strikethrough, code,
// headings of both the ATX and the setext forms, h1 and h2 ruled under as the body shown to read rules them,
// underline, the palette's colors), a task list item's mark is a checkbox, and links and code blocks are drawn as the
// body shown to read draws them. A line with the cursor or a selection (while the editor has the focus)
// shows its text as it is, with nothing on it: an IME composes there, out of any decoration. Only how the text is
// shown changes, never the text. Tables, images, quotes and other HTML stay text.

import { Decoration, ViewPlugin, WidgetType, syntaxTree } from "../vendor/codemirror.js";
import { BACKGROUND_COLORS, TEXT_COLORS } from "./palette.js";

// A format's tag, as web/markdown.py reads it: an opening one (an element's, or a color's span: its property and its
// color) or a closing one, any case of ASCII's letters only (without the `u` flag, `i` folds no other letter into
// one of ASCII's). A tag of another shape or with other attributes, or a color not in the palette, stays text.
const FORMAT_TAG = new RegExp(
  "^(?:<(?<open>u|b|i|s)>|</(?<close>u|b|i|s|span)>" +
    '|<span style="(?<property>color|background-color): ?(?<color>#[0-9a-f]{6});?">)$',
  "i",
);
// The palette of each property of a color's span: each color's light value to its dark one.
const PALETTES = {
  color: new Map(TEXT_COLORS.map((color) => [color.light, color.dark])),
  "background-color": new Map(BACKGROUND_COLORS.map((color) => [color.light, color.dark])),
};

const hidden = Decoration.replace({});
const strong = Decoration.mark({ class: "cm-md-strong" });
const emphasis = Decoration.mark({ class: "cm-md-em" });
const strike = Decoration.mark({ class: "cm-md-strike" });
const code = Decoration.mark({ class: "cm-md-code" });
const link = Decoration.mark({ class: "cm-md-link" });
const linkMark = Decoration.mark({ class: "cm-md-link-mark" });
const codeBlock = Decoration.line({ class: "cm-md-code-block" });
const headings = [1, 2, 3, 4, 5, 6].map((level) => Decoration.line({ class: `cm-md-h${level}` }));
// The rule under an h1 or an h2, apart from its size: a setext heading of several lines has its size on each of its
// lines and its rule under its last one only.
const headingRule = Decoration.line({ class: "cm-md-heading-rule" });
// The format of each element of a format's tag: <b> as ** shows, <i> as *, <s> as ~~.
const ELEMENTS = { u: Decoration.mark({ class: "cm-md-underline" }), b: strong, i: emphasis, s: strike };

// The mark of a task list item, as the checkbox toggles it.
const TASK_MARK = /^\[[ xX]\]$/;

// A task list item's mark shown as a checkbox: a click toggles it in the text ([ ] to [x], [x] and [X] to [ ]), an
// edit that undo takes back, without moving the cursor.
class CheckboxWidget extends WidgetType {
  constructor(checked) {
    super();
    this.checked = checked;
  }

  eq(other) {
    return other.checked === this.checked;
  }

  toDOM(view) {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "cm-md-checkbox";
    box.checked = this.checked;
    box.addEventListener("mousedown", (event) => event.preventDefault());
    box.addEventListener("click", (event) => {
      event.preventDefault();
      const from = view.posAtDOM(box);
      const mark = view.state.sliceDoc(from, from + 3);
      if (!TASK_MARK.test(mark)) return;
      view.dispatch({ changes: { from, to: from + 3, insert: mark === "[ ]" ? "[x]" : "[ ]" } });
    });
    return box;
  }
}

// Returns the decoration of a format's tag written as `text`: {tag, open}, with `open` the mark of an opening tag (null
// for a closing one); null when it is no format's tag.
function formatTag(text) {
  const match = FORMAT_TAG.exec(text);
  if (match === null) return null;
  const { open, close, property, color } = match.groups;
  if (open !== undefined) return { tag: open.toLowerCase(), open: ELEMENTS[open.toLowerCase()] };
  if (close !== undefined) return { tag: close.toLowerCase(), open: null };
  const light = color.toLowerCase();
  const dark = PALETTES[property.toLowerCase()].get(light);
  if (dark === undefined) return null;
  const style = `${property.toLowerCase()}: light-dark(${light}, ${dark})`;
  return { tag: "span", open: Decoration.mark({ attributes: { style } }) };
}

// Returns the HTML tags (HTMLTag nodes) in `node`, in order, but those of an image.
function htmlTags(node, found = []) {
  for (let child = node.firstChild; child !== null; child = child.nextSibling) {
    if (child.name === "HTMLTag") found.push(child);
    else if (child.name !== "Image") htmlTags(child, found);
  }
  return found;
}

// Adds to `items` the format's tags of one inline text (a paragraph or a heading), paired as web/markdown.py pairs
// them: from the left, a closing tag with the innermost tag still open when it is of the same element; each pair's
// tags hidden and the text between them in its format. The rest stay text.
function addFormatTags(node, state, items) {
  const opened = [];
  for (const tagNode of htmlTags(node)) {
    const tag = formatTag(state.sliceDoc(tagNode.from, tagNode.to));
    if (tag === null) continue;
    if (tag.open !== null) opened.push({ tag, node: tagNode });
    else if (opened.length > 0 && opened.at(-1).tag.tag === tag.tag) {
      const open = opened.pop();
      items.push(
        { kind: "replace", from: open.node.from, to: open.node.to, deco: hidden },
        { kind: "replace", from: tagNode.from, to: tagNode.to, deco: hidden },
        { kind: "mark", from: open.node.to, to: tagNode.from, deco: open.tag.open },
      );
    }
  }
}

// Returns the children of `node` named `name`.
function childrenNamed(node, name) {
  return node.node.getChildren(name);
}

// Adds a delimited inline (emphasis, strikethrough, code): `deco` on it, its marks (children named `markName`) hidden.
function addDelimited(node, deco, markName, items) {
  items.push({ kind: "mark", from: node.from, to: node.to, deco });
  for (const mark of childrenNamed(node, markName)) {
    items.push({ kind: "replace", from: mark.from, to: mark.to, deco: hidden });
  }
}

// Adds an ATX heading of `level`: its line's size (and the rule under it for an h1 or an h2), its marks (#, and a
// closing sequence) hidden with the spaces between them and its text.
function addHeading(node, level, state, items) {
  const line = state.doc.lineAt(node.from);
  items.push({ kind: "line", from: line.from, to: line.from, deco: headings[level - 1] });
  if (level <= 2) items.push({ kind: "line", from: line.from, to: line.from, deco: headingRule });
  for (const mark of childrenNamed(node, "HeaderMark")) {
    let { from, to } = mark;
    if (from === node.from) while (to < line.to && /[ \t]/.test(state.sliceDoc(to, to + 1))) to++;
    else while (from > line.from && /[ \t]/.test(state.sliceDoc(from - 1, from))) from--;
    items.push({ kind: "replace", from, to, deco: hidden });
  }
}

// Adds a setext heading of `level` (1 for `===`, 2 for `---`): each line of its text in its size, the rule under its
// last one, and its underline's line (its mark, HeaderMark) hidden from the line's start to its end, left as an empty
// line (a view plugin cannot replace a line break). The underline is hidden only while no line of the heading is
// active, so that the mark making it a heading shows while it is edited, as an ATX heading's line shows its `#`.
function addSetextHeading(node, level, state, items) {
  const mark = childrenNamed(node, "HeaderMark")[0];
  if (mark === undefined) return;
  const { doc } = state;
  const markLine = doc.lineAt(mark.from);
  for (let n = doc.lineAt(node.from).number; n < markLine.number; n++) {
    const { from } = doc.line(n);
    items.push({ kind: "line", from, to: from, deco: headings[level - 1] });
  }
  const last = doc.line(markLine.number - 1);
  items.push({ kind: "line", from: last.from, to: last.from, deco: headingRule });
  items.push({
    kind: "replace",
    from: markLine.from,
    to: markLine.to,
    deco: hidden,
    guardFrom: node.from,
    guardTo: node.to,
  });
}

// Adds a link: its text in the color of a link, its brackets and its destination muted.
function addLink(node, items) {
  const marks = childrenNamed(node, "LinkMark");
  if (marks.length < 2) return;
  items.push(
    { kind: "mark", from: node.from, to: marks[0].to, deco: linkMark },
    { kind: "mark", from: marks[0].to, to: marks[1].from, deco: link },
    { kind: "mark", from: marks[1].from, to: node.to, deco: linkMark },
  );
}

// Adds each line of a fenced code block, drawn as a code block (its fences stay).
function addCodeBlock(node, state, items) {
  for (let pos = node.from; pos <= node.to; ) {
    const line = state.doc.lineAt(pos);
    items.push({ kind: "line", from: line.from, to: line.from, deco: codeBlock });
    pos = line.to + 1;
  }
}

// The nodes not looked into: shown as text.
const LEFT_AS_TEXT = new Set(["Table", "Image"]);
const HEADING = /^ATXHeading([1-6])$/;
const SETEXT_HEADING = /^SetextHeading([12])$/;
// The nodes of one inline text, in which the format's tags pair: a paragraph (a task list item's is a Task), a heading.
const INLINE_TEXTS = /^(?:Paragraph|Task|ATXHeading[1-6]|SetextHeading[12])$/;

// Adds the decorations of `node` (as the syntax tree is entered) to `items`; returns false for a node whose children
// are not looked into.
function visit(node, state, items) {
  if (LEFT_AS_TEXT.has(node.name)) return false;
  const heading = HEADING.exec(node.name);
  if (heading !== null) addHeading(node, Number(heading[1]), state, items);
  const setext = SETEXT_HEADING.exec(node.name);
  if (setext !== null) addSetextHeading(node, Number(setext[1]), state, items);
  if (INLINE_TEXTS.test(node.name)) addFormatTags(node.node, state, items);
  switch (node.name) {
    case "StrongEmphasis":
      addDelimited(node, strong, "EmphasisMark", items);
      break;
    case "Emphasis":
      addDelimited(node, emphasis, "EmphasisMark", items);
      break;
    case "Strikethrough":
      addDelimited(node, strike, "StrikethroughMark", items);
      break;
    case "InlineCode":
      addDelimited(node, code, "CodeMark", items);
      return false;
    case "Link":
      addLink(node, items);
      break;
    case "TaskMarker": {
      const checked = state.sliceDoc(node.from, node.to) !== "[ ]";
      const deco = Decoration.replace({ widget: new CheckboxWidget(checked) });
      items.push({ kind: "replace", from: node.from, to: node.to, deco });
      break;
    }
    case "FencedCode":
      addCodeBlock(node, state, items);
      return false;
  }
  return true;
}

// Returns the numbers of the lines with the cursor or a selection while the editor has the focus.
function activeLines(view) {
  const lines = new Set();
  if (!view.hasFocus) return lines;
  const { doc } = view.state;
  for (const range of view.state.selection.ranges) {
    for (let n = doc.lineAt(range.from).number; n <= doc.lineAt(range.to).number; n++) lines.add(n);
  }
  return lines;
}

// Returns the ranges of the decoration `item` on the lines not in `active`: a mark split into its lines, a hidden
// range or a widget only when none of its lines (or of the lines from its `guardFrom` to its `guardTo`, when it has
// them) is active, a line's decoration when its line is not.
function rangesOf(item, doc, active) {
  const first = doc.lineAt(item.from);
  if (item.kind === "line") return active.has(first.number) ? [] : [item.deco.range(item.from)];
  const last = doc.lineAt(item.to);
  if (item.kind === "replace") {
    const guardFirst = doc.lineAt(item.guardFrom ?? item.from).number;
    const guardLast = doc.lineAt(item.guardTo ?? item.to).number;
    for (let n = guardFirst; n <= guardLast; n++) if (active.has(n)) return [];
    return item.from < item.to ? [item.deco.range(item.from, item.to)] : [];
  }
  const ranges = [];
  for (let n = first.number; n <= last.number; n++) {
    const line = doc.line(n);
    const from = Math.max(item.from, line.from);
    const to = Math.min(item.to, line.to);
    if (!active.has(n) && from < to) ranges.push(item.deco.range(from, to));
  }
  return ranges;
}

// Returns the decorations of the visible part of `view`.
function decorate(view) {
  const { state } = view;
  const items = [];
  syntaxTree(state).iterate({
    from: view.viewport.from,
    to: view.viewport.to,
    enter: (node) => visit(node, state, items),
  });
  const active = activeLines(view);
  return Decoration.set(
    items.flatMap((item) => rangesOf(item, state.doc, active)),
    true,
  );
}

// The live preview, as an extension of the editor: drawn again when the text, the selection, the focus, the visible
// part or the syntax tree (parsed in the background) changes.
export const livePreview = ViewPlugin.fromClass(
  class {
    constructor(view) {
      this.decorations = decorate(view);
    }

    update(update) {
      if (
        update.docChanged ||
        update.selectionSet ||
        update.focusChanged ||
        update.viewportChanged ||
        syntaxTree(update.startState) !== syntaxTree(update.state)
      )
        this.decorations = decorate(update.view);
    }
  },
  { decorations: (plugin) => plugin.decorations },
);
