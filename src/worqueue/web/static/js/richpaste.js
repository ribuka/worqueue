// The paste with formats into the body field of the detail panel's form: the HTML of the clipboard made Markdown with
// the format tags of the body (htmlToMarkdown, by turndown with rules added), and the editor's paste that puts it
// (Ctrl+Shift+V leaves the paste to the editor, which puts the plain text).
//
// The formats of the text (bold, italic, strikethrough, underline, colors, links) are not written by turndown's rules
// of their elements: each piece of text is marked with the formats it shows (from its elements and their styles), and
// once turndown has made the Markdown, the marks of each line are written around the text, nested always in the same
// order, by Markdown's marks where CommonMark reads them (formatting.js's markFits) and by the tags elsewhere.

import { EditorView } from "../vendor/codemirror.js";
import { TurndownService, tables } from "../vendor/turndown.js";
import { markFits } from "./formatting.js";
import { BACKGROUND_COLORS, TEXT_COLORS } from "./palette.js";

// --- Colors ---

// A color whose OKLCH chroma is below this has no color (black, white, gray): a page's theme gives them to all its
// text and background, which is not a color the text was given.
const MIN_CHROMA = 0.04;
// A color whose opacity is below this has no color (a light highlight, such as that of a selection).
const MIN_ALPHA = 0.5;

// Returns the OKLab of a color written `#rrggbb` or `rgba(r, g, b, a)` (as a canvas reads a color back): [L, a, b].
function oklab(color) {
  const channels = color.startsWith("#")
    ? [1, 3, 5].map((i) => Number.parseInt(color.slice(i, i + 2), 16))
    : color.match(/[\d.]+/g).slice(0, 3).map(Number);
  const [r, g, b] = channels.map((c) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

// Each palette's colors with their OKLab: [{light, lab}].
const withLab = (colors) => colors.map(({ light }) => ({ light, lab: oklab(light) }));
const TEXT_LABS = withLab(TEXT_COLORS);
const BACKGROUND_LABS = withLab(BACKGROUND_COLORS);

let canvasContext = null;

// Returns a CSS color value as a canvas reads it back (`#rrggbb`, or `rgba(...)` for one not opaque), or null for a
// value it does not read (it then keeps the value before, so two values before tell it).
function readColor(value) {
  canvasContext ??= document.createElement("canvas").getContext("2d");
  const read = (before) => {
    canvasContext.fillStyle = before;
    canvasContext.fillStyle = value;
    return canvasContext.fillStyle;
  };
  const color = read("#000000");
  return color === read("#ffffff") ? color : null;
}

// Returns the light value of the color of `labs` (a palette with its OKLab) nearest to the CSS color `value` in OKLab,
// or null for no color: a value not read, a color too transparent, or one of too little chroma.
function paletteColor(value, labs) {
  const color = readColor(value);
  if (color === null) return null;
  if (color.startsWith("rgba") && Number(color.match(/[\d.]+/g)[3]) < MIN_ALPHA) return null;
  const [l, a, b] = oklab(color);
  if (Math.hypot(a, b) < MIN_CHROMA) return null;
  let nearest = null;
  let distance = Infinity;
  for (const entry of labs) {
    const d = Math.hypot(entry.lab[0] - l, entry.lab[1] - a, entry.lab[2] - b);
    if (d < distance) [nearest, distance] = [entry.light, d];
  }
  return nearest;
}

// --- The formats of a piece of text ---

// The formats, from the outermost to the innermost, as they are nested around text: a link, a background color, a
// text color, underline, strikethrough, bold, italic. A piece of text has a value for each (null for none).
const LINK = 0;
const BACKGROUND = 1;
const COLOR = 2;
const UNDERLINE = 3;
const STRIKE = 4;
const BOLD = 5;
const ITALIC = 6;
const LEVELS = 7;
// The Markdown mark of the formats written by a mark where CommonMark reads it, and their tag elsewhere.
const MARKS = { [STRIKE]: ["~~", "<s>", "</s>"], [BOLD]: ["**", "<b>", "</b>"], [ITALIC]: ["*", "<i>", "</i>"] };

// The schemes of the links kept (the server's Markdown does not link the others).
const LINK_SCHEME = /^(?:https?|mailto):/i;
// The weight from which a text is bold.
const BOLD_WEIGHT = 600;

// Returns whether the CSS font weight `value` is bold.
function isBoldWeight(value) {
  if (value === "bold" || value === "bolder") return true;
  const weight = Number(value);
  return Number.isFinite(weight) && weight >= BOLD_WEIGHT;
}

// Returns whether the CSS font style `value` is italic.
const isItalicStyle = (value) => value === "italic" || value.startsWith("oblique");

// Returns how `element` decides a format set by a style or by tags: by `read(value)` when the style's `value` is
// given, true when it is one of `tags`, otherwise undefined (it does not decide).
function decided(element, value, read, tags) {
  if (value) return read(value);
  return tags.includes(element.nodeName) ? true : undefined;
}

// Returns the elements from `node`'s parent (or `node` itself, an element) up to the document's root.
function elementsOf(node) {
  const elements = [];
  for (let e = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement; e !== null; e = e.parentElement) {
    elements.push(e);
  }
  return elements;
}

// Returns the value of the nearest of `elements` that decides it: `decide(element)` returns its value, or undefined
// when the element does not decide (the value is inherited from its parent). Null when none decides.
function nearest(elements, decide) {
  for (const element of elements) {
    const value = decide(element);
    if (value !== undefined) return value;
  }
  return null;
}

// Returns whether the text decoration of `element` (its tag or its style) has `line` (`underline`, `line-through`).
function decorates(element, line, tags) {
  const decoration = element.style.textDecorationLine || element.style.textDecoration;
  return tags.includes(element.nodeName) || decoration.includes(line);
}

// Returns the formats of `node` (a text, or an inline code element) as the values of the levels.
function formatsOf(node) {
  const elements = elementsOf(node);
  const formats = new Array(LEVELS).fill(null);
  const link = elements.find((e) => e.nodeName === "A" && e.hasAttribute("href"));
  const href = link?.getAttribute("href").trim();
  formats[LINK] = href !== undefined && LINK_SCHEME.test(href) ? href : null;
  formats[BACKGROUND] = nearest(elements, (e) =>
    e.style.backgroundColor ? paletteColor(e.style.backgroundColor, BACKGROUND_LABS) : undefined,
  );
  formats[COLOR] = nearest(elements, (e) => (e.style.color ? paletteColor(e.style.color, TEXT_LABS) : undefined));
  // A decoration is drawn on the text inside the element whatever its descendants say. A link's own underline is not
  // a format of its text.
  const underlined = elements.some((e) => decorates(e, "underline", ["U", "INS"]));
  formats[UNDERLINE] = underlined && link === undefined ? true : null;
  formats[STRIKE] = elements.some((e) => decorates(e, "line-through", ["S", "DEL", "STRIKE"])) ? true : null;
  formats[BOLD] = nearest(elements, (e) => decided(e, e.style.fontWeight, isBoldWeight, ["B", "STRONG"])) || null;
  formats[ITALIC] = nearest(elements, (e) => decided(e, e.style.fontStyle, isItalicStyle, ["I", "EM"])) || null;
  return formats;
}

// --- Marking the text with its formats ---

// The marks put in the Markdown around a piece of text: OPEN, the number of its formats, SEPARATOR, the text, CLOSE.
// They are characters of the Private Use Area, taken out of the text of the HTML first.
const OPEN = "\uE000";
const SEPARATOR = "\uE001";
const CLOSE = "\uE002";
const PRIVATE_MARKS = /[\uE000-\uE002]/g;
// The element that holds a piece of text marked (an inline element turndown does not know).
const PIECE = "wq-piece";
// The marks of a piece not written (one cut by a line's end, which turndown does not make), taken away at the end.
const LEFT_MARKS = new RegExp(`${OPEN}\\d+${SEPARATOR}|${CLOSE}`, "g");

// The elements left out with all they hold.
const LEFT_OUT = "style, script, head, meta, title, img";

// Prepares the document parsed from the HTML for turndown: leaves out what is not pasted, makes the first row of a
// table without a heading row its heading, and puts each piece of text outside code blocks (and each inline code) in
// a PIECE element numbered by its formats in `pieces` (the index of its formats).
function prepare(body, pieces) {
  for (const element of body.querySelectorAll(LEFT_OUT)) element.remove();
  for (const table of body.querySelectorAll("table")) headTable(table);
  const document = body.ownerDocument;
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_COMMENT);
  const nodes = [];
  for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) nodes.push(node);
  for (const node of nodes) {
    if (node.nodeType === Node.COMMENT_NODE) {
      node.remove();
      continue;
    }
    node.nodeValue = node.nodeValue.replace(PRIVATE_MARKS, "");
    if (node.parentElement.closest("pre") !== null || node.nodeValue.trim() === "") continue;
    const code = node.parentElement.closest("code");
    const target = code ?? node;
    if (code !== null && code.parentElement?.nodeName === PIECE.toUpperCase()) continue;
    const piece = document.createElement(PIECE);
    piece.dataset.formats = String(pieces.push(formatsOf(target)) - 1);
    target.replaceWith(piece);
    piece.append(target);
  }
}

// Makes the first row of `table` its heading row when it is not in a `thead`, by moving it into one put first in the
// table (the GFM plugin reads a row of `thead` as the heading whatever comes before it): Markdown's table needs one.
// Its caption goes before it as a paragraph.
function headTable(table) {
  const document = table.ownerDocument;
  if (table.caption !== null) {
    const paragraph = document.createElement("p");
    paragraph.append(...table.caption.childNodes);
    table.before(paragraph);
    table.caption.remove();
  }
  const first = table.rows[0];
  if (first === undefined || first.parentElement.nodeName === "THEAD") return;
  const head = document.createElement("thead");
  head.append(first);
  table.prepend(head);
}

// --- Turndown ---

const content = (text) => text;
// The elements of the formats, whose own rules turndown would apply.
const FORMAT_ELEMENTS = ["a", "b", "strong", "i", "em", "s", "del", "strike", "u", "ins"];

// Returns the fence of a code block holding `code`: longer than any run of backticks in it.
function fenceOf(code) {
  const longest = Math.max(2, ...(code.match(/`+/g) ?? []).map((run) => run.length));
  return "`".repeat(longest + 1);
}

// Returns the service converting the prepared document.
function createService() {
  const service = new TurndownService({
    headingStyle: "atx",
    codeBlockStyle: "fenced",
    fence: "```",
    bulletListMarker: "-",
    emDelimiter: "*",
    strongDelimiter: "**",
  });
  service.use(tables);
  // `<` is escaped too, so that text never reads as a format's tag.
  const escape = service.escape.bind(service);
  service.escape = (text) => escape(text).replace(/</g, "\\<");
  // Later rules win. The formats are written from the pieces' marks (see the top of the module).
  service.addRule("formats", { filter: FORMAT_ELEMENTS, replacement: content });
  service.addRule("piece", {
    filter: (node) => node.nodeName === PIECE.toUpperCase(),
    replacement: (text, node) => `${OPEN}${node.dataset.formats}${SEPARATOR}${text}${CLOSE}`,
  });
  service.addRule("listItem", { filter: "li", replacement: listItem });
  service.addRule("codeBlock", { filter: "pre", replacement: codeBlock });
  service.addRule("table", { filter: "table", replacement: table });
  // A line break in a table's cell, which the plugin writes `<br>`: without Markdown's two spaces before it.
  service.addRule("cellBreak", {
    filter: (node) => node.nodeName === "BR" && node.closest("td, th") !== null,
    replacement: () => "\n",
  });
  return service;
}

// A list item: one space after its marker, the lines inside it indented by the marker's width.
function listItem(text, node) {
  const parent = node.parentNode;
  let marker = "- ";
  if (parent.nodeName === "OL") {
    const start = Number(parent.getAttribute("start") ?? 1);
    marker = `${(Number.isFinite(start) ? start : 1) + [...parent.children].indexOf(node)}. `;
  }
  const paragraph = /\n$/.test(text);
  const inner = text.replace(/^\n+|\n+$/g, "") + (paragraph ? "\n" : "");
  return marker + inner.replace(/\n/g, `\n${" ".repeat(marker.length)}`) + (node.nextSibling ? "\n" : "");
}

// A code block, from `pre` (a `code` inside it gives its language by a class `language-<name>`).
function codeBlock(_text, node) {
  const code = node.textContent.replace(/\n$/, "");
  const language = node.querySelector("code")?.className.match(/language-(\S+)/)?.[1] ?? "";
  const fence = fenceOf(code);
  return `\n\n${fence}${language}\n${code}\n${fence}\n\n`;
}

// A table, its rows made by the GFM plugin: always Markdown (the plugin keeps some tables as HTML), and a table of one
// cell, or holding a table, as its cells' text.
function table(text, node) {
  if (node.querySelector("table") !== null || (node.rows.length === 1 && node.rows[0].cells.length <= 1)) return text;
  return `\n\n${text.replace(/\n+/g, "\n").trim()}\n\n`;
}

// --- Writing the formats ---

// Returns the pieces of `line`: [{text, formats}], the text outside the marks with no formats, each piece's spaces at
// its ends apart with no formats (they are given the formats around them by giveSpaces).
function piecesOf(line, formats) {
  const pieces = [];
  const pattern = new RegExp(`${OPEN}(\\d+)${SEPARATOR}([^${CLOSE}]*)${CLOSE}`, "g");
  let at = 0;
  for (const match of line.matchAll(pattern)) {
    pieces.push({ text: line.slice(at, match.index), formats: null });
    const [, lead, core, trail] = match[2].match(/^(\s*)(.*?)(\s*)$/s);
    pieces.push(
      { text: lead, formats: null },
      { text: core, formats: formats[match[1]] },
      { text: trail, formats: null },
    );
    at = match.index + match[0].length;
  }
  pieces.push({ text: line.slice(at), formats: null });
  return pieces.filter(({ text }) => text !== "");
}

// The number of the first level from which `a` and `b` (formats, or null for none) differ.
function sharedLevels(a, b) {
  if (a === null || b === null) return 0;
  let level = 0;
  while (level < LEVELS && a[level] === b[level]) level++;
  return level;
}

// Gives each piece of spaces the formats of the pieces of text on both its sides that stay open over it: those of the
// levels before the first where they differ (none at the line's ends). Other text without formats keeps none.
function giveSpaces(pieces) {
  const texts = pieces.map((piece, i) => (piece.formats !== null ? i : -1));
  return pieces.map((piece, i) => {
    if (piece.formats !== null || piece.text.trim() !== "") return piece;
    const before = texts.slice(0, i).findLast((j) => j >= 0);
    const after = texts.slice(i + 1).find((j) => j >= 0);
    if (before === undefined || after === undefined) return piece;
    const a = pieces[before].formats;
    const b = pieces[after].formats;
    const shared = sharedLevels(a, b);
    return { text: piece.text, formats: [...a.slice(0, shared), ...new Array(LEVELS - shared).fill(null)] };
  });
}

// Returns the character `c` percent-encoded (a link's destination is written without parentheses or spaces).
const percentEncoded = (c) => `%${c.charCodeAt(0).toString(16).toUpperCase().padStart(2, "0")}`;

// Returns the opening and closing of `level` of value `value` written by its mark (`tag` false) or its tag.
function wrapper(level, value, tag) {
  if (level === LINK) return ["[", `](${value.replace(/[()\s]/g, percentEncoded)})`];
  if (level === BACKGROUND) return [`<span style="background-color: ${value}">`, "</span>"];
  if (level === COLOR) return [`<span style="color: ${value}">`, "</span>"];
  if (level === UNDERLINE) return ["<u>", "</u>"];
  const [mark, open, close] = MARKS[level];
  return tag ? [open, close] : [mark, mark];
}

// Writes the pieces with their formats, the formats of `tags` (a set of the keys `<level>:<first piece>`) by their
// tags. Returns {text, marks}: the line, and where each format written by its mark is ({key, mark, openFrom, openTo,
// closeFrom, closeTo}).
function write(pieces, tags) {
  let text = "";
  const marks = [];
  const writeRange = (from, to, level) => {
    if (level === LEVELS) {
      for (let i = from; i < to; i++) text += pieces[i].text;
      return;
    }
    let i = from;
    while (i < to) {
      const value = pieces[i].formats?.[level] ?? null;
      let end = i + 1;
      while (end < to && (pieces[end].formats?.[level] ?? null) === value) end++;
      if (value === null) {
        writeRange(i, end, level + 1);
      } else {
        const key = `${level}:${i}`;
        const [open, close] = wrapper(level, value, tags.has(key));
        const openFrom = text.length;
        text += open;
        const openTo = text.length;
        writeRange(i, end, level + 1);
        const closeFrom = text.length;
        text += close;
        if (level in MARKS && !tags.has(key)) {
          marks.push({ key, mark: open, openFrom, openTo, closeFrom, closeTo: text.length });
        }
      }
      i = end;
    }
  };
  writeRange(0, pieces.length, 0);
  return { text, marks };
}

// Returns `line` with the formats of its pieces written: a format by its mark where CommonMark reads it there, by its
// tag elsewhere. A mark that a tag next to it makes unread is turned into its tag in turn, until all marks are read.
function writeLine(line, formats) {
  if (!line.includes(OPEN)) return line;
  const pieces = giveSpaces(piecesOf(line, formats));
  const tags = new Set();
  for (;;) {
    const { text, marks } = write(pieces, tags);
    const unread = marks.filter(
      (m) =>
        !markFits(text.slice(0, m.openFrom), text.slice(m.openTo, m.closeFrom), text.slice(m.closeTo), m.mark),
    );
    if (unread.length === 0) return text;
    for (const { key } of unread) tags.add(key);
  }
}

// Returns the Markdown of `html` (the clipboard's `text/html`): its blocks and formats as turndown and the rules above
// write them, with the format tags of the body, without blank lines at its ends. Empty when it holds no text.
export function htmlToMarkdown(html) {
  const document = new DOMParser().parseFromString(html, "text/html");
  const formats = [];
  prepare(document.body, formats);
  const markdown = createService().turndown(document.body);
  return markdown
    .split("\n")
    .map((line) => writeLine(line, formats))
    .join("\n")
    .replace(LEFT_MARKS, "")
    .replace(/^(?:[ \t]*\n)+|(?:\n[ \t]*)+$/g, "");
}

// --- The paste ---

// Wires the paste with formats into the body field `editor` (bodyeditor.js). Its handlers come after the images' paste
// (images.js, added to the editor before): a paste with images never reaches them.
// - Ctrl+Shift+V (⌘+Shift+V on a Mac) raises a flag that the next paste uses to leave the paste to the editor (the
//   plain text); any other key pressed takes it down.
// - Otherwise a paste with `text/html` puts its Markdown in place of the selection (one edit, which undo takes back,
//   sending an `input` event). One whose Markdown is empty, or without `text/html`, is left to the editor.
export function wireRichPaste(editor) {
  let plain = false;
  editor.addExtension(
    // An observer sees each key, also those the editor's keys take.
    EditorView.domEventObservers({
      keydown(event) {
        plain = (event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === "v";
      },
    }),
  );
  editor.addExtension(
    EditorView.domEventHandlers({
      paste(event) {
        const wasPlain = plain;
        plain = false;
        if (wasPlain) return false;
        const markdown = htmlToMarkdown(event.clipboardData?.getData("text/html") ?? "");
        if (markdown === "") return false;
        event.preventDefault();
        pasteText(editor, markdown);
        return true;
      },
    }),
  );
}

// Puts `text` in place of the selection of the body field `editor`.
export function pasteText(editor, text) {
  const { from, to } = editor.selection;
  editor.replace(from, to, text);
}
