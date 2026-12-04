// The formats of the body field's toolbar and shortcuts, on the body's Markdown text, without the DOM: each function
// takes the text and its selection [from, to) and returns the change to make, {from, to, insert, selectionFrom,
// selectionTo} (the selection counted in the changed text), or null for no change.
// - The formats that wrap text (bold, italic, underline, strike, colors, inline code) wrap the selection on one line,
//   and on several lines the text of each line after its marks (a format's tag does not pair across lines).
// - The formats of a line (heading, list, quote, indent) set the marks of each line of the selection.

// The marks a line starts with: its indent, a quote's `>`, a list item's marker (a task's box after it), a heading's
// `#`s. What follows is the line's text.
const LINE_MARKS = /^([ \t]*)(> ?)?((?:[-*+]|\d{1,9}[.)]) (?:\[[ xX]\] )?)?(#{1,6} )?/;
// A list item's marker without a task's box: its width is the indent of the items inside it.
const LIST_MARKER = /^(?:[-*+]|\d{1,9}[.)]) /;
const TASK_BOX = /\[[ xX]\] $/;
const NUMBERED = /^\d/;
const FENCE = "```";

// Unicode whitespace and punctuation as CommonMark 0.31 defines them for the flanking of delimiter runs (the start
// and end of the text count as whitespace).
const WHITESPACE = /^[\p{Zs}\t\n\f\r]$/u;
const PUNCTUATION = /^[\p{P}\p{S}]$/u;

// Returns the marks of `line`: {indent, quote, list, heading, text}.
function marksOf(line) {
  const [whole, indent, quote = "", list = "", heading = ""] = line.match(LINE_MARKS);
  return { indent, quote, list, heading, text: line.slice(whole.length) };
}

// Returns the length of the marks of `marks`.
function prefixLength({ indent, quote, list, heading }) {
  return indent.length + quote.length + list.length + heading.length;
}

// Returns a line from its marks.
function lineOf(marks) {
  return marks.indent + marks.quote + marks.list + marks.heading + marks.text;
}

const isBlank = (line) => line.trim() === "";

// Returns the lines the selection [from, to) is on: {start, end, lines} (`end` before the last line's "\n"). A
// selection that ends at the start of a line, after a character, leaves that line out.
function linesOf(text, from, to) {
  // lastIndexOf from -1 still looks at position 0: a text starting with "\n" would start its first line after it.
  const start = from === 0 ? 0 : text.lastIndexOf("\n", from - 1) + 1;
  const last = to > from && text[to - 1] === "\n" ? to - 1 : to;
  const next = text.indexOf("\n", last);
  const end = next === -1 ? text.length : next;
  return { start, end, lines: text.slice(start, end).split("\n") };
}

// Returns the change replacing the lines [start, end) by `changed`, with the selection [from, to) moved with the
// marks of its lines: a position in a line's text stays on the same character, one inside its old marks goes after
// the new ones, and one at the line's start stays there. Returns null when no line changed.
function changeLines(text, from, to, { start, end, lines }, changed) {
  if (changed.every((line, i) => line === lines[i])) return null;
  const move = (position) => {
    let oldStart = start;
    let newStart = start;
    for (let i = 0; i < lines.length; i++) {
      const oldEnd = oldStart + lines[i].length;
      if (position <= oldEnd || i === lines.length - 1) {
        const offset = position - oldStart;
        const oldPrefix = prefixLength(marksOf(lines[i]));
        const newPrefix = prefixLength(marksOf(changed[i]));
        if (offset <= 0) return newStart;
        if (offset < oldPrefix) return newStart + newPrefix;
        return newStart + Math.min(offset - oldPrefix + newPrefix, changed[i].length);
      }
      oldStart = oldEnd + 1;
      newStart += changed[i].length + 1;
    }
    return position;
  };
  return { from: start, to: end, insert: changed.join("\n"), selectionFrom: move(from), selectionTo: move(to) };
}

// Returns the change replacing the lines [start, end) by `changed`, the changed lines selected.
function replaceLines({ start, end }, changed) {
  const insert = changed.join("\n");
  return { from: start, to: end, insert, selectionFrom: start, selectionTo: start + insert.length };
}

// --- Flanking (CommonMark 0.31, 6.2) ---

const kindOf = (char) =>
  char === undefined || WHITESPACE.test(char) ? "space" : PUNCTUATION.test(char) ? "punct" : "other";

// Whether a delimiter run between the characters `before` and `after` (undefined at the text's ends) is left-flanking:
// not followed by whitespace, and not followed by punctuation unless preceded by whitespace or punctuation.
function leftFlanking(before, after) {
  const next = kindOf(after);
  return next === "other" || (next === "punct" && kindOf(before) !== "other");
}

// Whether a delimiter run between the characters `before` and `after` is right-flanking (the mirror of the left).
function rightFlanking(before, after) {
  return leftFlanking(after, before);
}

// Return the character (a code point, not half of a surrogate pair) before and after the position `at` of `text`
// (counted in UTF-16 units, as CodeMirror's positions), or undefined at its ends.
function charBefore(text, at) {
  if (at <= 0) return undefined;
  const pair = at >= 2 ? text.codePointAt(at - 2) : 0;
  return String.fromCodePoint(pair > 0xffff ? pair : text.codePointAt(at - 1));
}

function charAfter(text, at) {
  return at < text.length ? String.fromCodePoint(text.codePointAt(at)) : undefined;
}

// Returns the run of `char` in `text` around the position `at`: [start, end).
function runAround(text, at, char) {
  let start = at;
  let end = at;
  while (start > 0 && text[start - 1] === char) start--;
  while (end < text.length && text[end] === char) end++;
  return [start, end];
}

// Whether `inner` written between `before` and `after` and wrapped by `mark` (`**`, `*` or `~~`) is emphasis by
// CommonMark: its opening run is left-flanking and its closing run right-flanking (the runs count the same character
// next to the mark). Where it is not, the toolbar (and the paste of the next Issue) writes the format's tag instead.
export function markFits(before, inner, after, mark) {
  const text = before + mark + inner + mark + after;
  const char = mark[0];
  const [openStart, openEnd] = runAround(text, before.length, char);
  const [closeStart, closeEnd] = runAround(text, before.length + mark.length + inner.length, char);
  if (openEnd > closeStart) return false;
  return (
    leftFlanking(charBefore(text, openStart), charAfter(text, openEnd)) &&
    rightFlanking(charBefore(text, closeStart), charAfter(text, closeEnd))
  );
}

// --- Formats that wrap text ---

// A way to write a format around text. Each finds itself in the text and returns the length found (0 for none):
// `openBefore(s)` an opening at the end of `s`, `closeAfter(s)` a closing at its start, `openAt(s)` an opening at its
// start, `closeAt(s)` a closing at its end.

// The form of a Markdown mark (`**`, `*`, `~~`, `` ` ``). A run of the mark's character is the mark only when its
// length is one of `runs` (a run of `*` is italic (1), bold (2) or both (3)).
function markForm(mark, runs = [mark.length]) {
  const runAt = (chars) => {
    let n = 0;
    while (n < chars.length && chars[n] === mark[0]) n++;
    return runs.includes(n) ? mark.length : 0;
  };
  const atEnd = (s) => runAt([...s].reverse());
  const atStart = (s) => runAt([...s]);
  return { mark, open: mark, close: mark, openBefore: atEnd, closeAfter: atStart, openAt: atStart, closeAt: atEnd };
}

// The form of a tag: `open` and `close` written, `opening` a regular expression of the openings found (case is
// ignored, as the server reads the tags).
function tagForm(open, close, opening = new RegExp(open)) {
  const atEnd = new RegExp(`(?:${opening.source})$`, "i");
  const atStart = new RegExp(`^(?:${opening.source})`, "i");
  const lower = close.toLowerCase();
  return {
    open,
    close,
    openBefore: (s) => s.match(atEnd)?.[0].length ?? 0,
    closeAfter: (s) => (s.slice(0, close.length).toLowerCase() === lower ? close.length : 0),
    openAt: (s) => s.match(atStart)?.[0].length ?? 0,
    closeAt: (s) => (s.slice(-close.length).toLowerCase() === lower ? close.length : 0),
  };
}

// A format that wraps text: `forms`, the ways it may be written (all found), the first a mark written where it fits
// and the second the tag written elsewhere; `replace`, a format found is rewritten in the first form (a color) instead
// of taken away.
export const BOLD = { forms: [markForm("**", [2, 3]), tagForm("<b>", "</b>")] };
export const ITALIC = { forms: [markForm("*", [1, 3]), tagForm("<i>", "</i>")] };
export const STRIKE = { forms: [markForm("~~"), tagForm("<s>", "</s>")] };
export const UNDERLINE = { forms: [tagForm("<u>", "</u>")] };
const CODE = { forms: [markForm("`")] };

// The opening of a color's span of `property`, as the server reads it (web/markdown.py).
const colorOpening = (property) => new RegExp(`<span style="${property}:[ ]?#[0-9a-fA-F]{6};?">`);

// Returns the format of a color's span of `property` (`color` or `background-color`) in `color` (its light value), or
// the format taking a span of that property away for null. Any color's span of that property is found.
function colorFormat(property, color) {
  const form = tagForm(color === null ? "" : `<span style="${property}: ${color}">`, "</span>", colorOpening(property));
  return { forms: [form], replace: color !== null, remove: color === null };
}

// Returns where `format` is written around the text [s, e) of `text`, just outside it or at its own ends: {form,
// openFrom, openTo, closeFrom, closeTo}, or null.
function found(text, s, e, format) {
  for (const form of format.forms) {
    const before = form.openBefore(text.slice(0, s));
    const after = form.closeAfter(text.slice(e));
    if (before && after) return { form, openFrom: s - before, openTo: s, closeFrom: e, closeTo: e + after };
  }
  const inner = text.slice(s, e);
  for (const form of format.forms) {
    const head = form.openAt(inner);
    const tail = form.closeAt(inner);
    if (head && tail && head + tail <= inner.length) {
      return { form, openFrom: s, openTo: s + head, closeFrom: e - tail, closeTo: e };
    }
  }
  return null;
}

// Returns the opening and closing that wrap the text [s, e) of `text` in `format`: its mark where the mark is emphasis
// there, otherwise its tag (the mark for an empty text, where what is typed next is not known).
function wrappers(text, s, e, format) {
  const [first, second] = format.forms;
  if (first.mark === undefined || second === undefined || s === e) return first;
  return markFits(text.slice(0, s), text.slice(s, e), text.slice(e), first.mark) ? first : second;
}

// Returns the text [s, e) of `text` wrapped in `format`, or with `format` taken away (or its color replaced) when it
// is there: {text, start, end}, where the text between the marks is in the new text.
function toggleSegment(text, s, e, format) {
  const there = found(text, s, e, format);
  if (there !== null) {
    const open = format.replace ? format.forms[0].open : "";
    const close = format.replace ? text.slice(there.closeFrom, there.closeTo) : "";
    const inner = text.slice(there.openTo, there.closeFrom);
    const changed = text.slice(0, there.openFrom) + open + inner + close + text.slice(there.closeTo);
    const start = there.openFrom + open.length;
    return { text: changed, start, end: start + inner.length };
  }
  if (format.remove) return { text, start: s, end: e };
  const { open, close } = wrappers(text, s, e, format);
  const changed = text.slice(0, s) + open + text.slice(s, e) + close + text.slice(e);
  return { text: changed, start: s + open.length, end: e + open.length };
}

// Returns the change of a selection on one line (the line [start, end)): its text without the spaces at its ends,
// and not before the line's marks, wrapped (an empty selection gets the marks with the cursor between them), or
// with the format taken away when it is there.
function toggleInLine(text, from, to, { start, end }, format) {
  let s = Math.max(from, start + prefixLength(marksOf(text.slice(start, end))));
  let e = Math.max(s, Math.min(to, end));
  while (s < e && /\s/.test(text[s])) s++;
  while (e > s && /\s/.test(text[e - 1])) e--;
  const done = toggleSegment(text, s, e, format);
  if (done.text === text) return null;
  const insert = done.text.slice(start, done.text.length - (text.length - end));
  return { from: start, to: end, insert, selectionFrom: done.start, selectionTo: done.end };
}

// Returns the change of a selection over several lines: the text of each line not blank wrapped, or with the format
// taken away when every such line has it (only the lines without it are wrapped otherwise). A color is set on each
// line (replacing the color of a span there), or taken away from each.
function toggleLines(range, format) {
  const marks = range.lines.map(marksOf);
  const filled = marks.filter((m) => !isBlank(m.text));
  const ends = (m) => [m.text.length - m.text.trimStart().length, m.text.trimEnd().length];
  const has = (m) => found(m.text, ...ends(m), format) !== null;
  const keepWrapped = !format.replace && !format.remove && !filled.every(has);
  const changed = marks.map((m) => {
    if (isBlank(m.text) || (keepWrapped && has(m))) return lineOf(m);
    return lineOf({ ...m, text: toggleSegment(m.text, ...ends(m), format).text });
  });
  if (changed.every((line, i) => line === range.lines[i])) return null;
  return replaceLines(range, changed);
}

// Returns the change wrapping the selection in `format`, or taking `format` away when it is there.
function toggleFormat(text, from, to, format) {
  const range = linesOf(text, from, to);
  return range.lines.length === 1 ? toggleInLine(text, from, to, range, format) : toggleLines(range, format);
}

// The formats of the toolbar's B, I, U and S: `**` (`<b>`), `*` (`<i>`), `<u>`, `~~` (`<s>`).
export function toggleBold(text, from, to) {
  return toggleFormat(text, from, to, BOLD);
}

export function toggleItalic(text, from, to) {
  return toggleFormat(text, from, to, ITALIC);
}

export function toggleUnderline(text, from, to) {
  return toggleFormat(text, from, to, UNDERLINE);
}

export function toggleStrike(text, from, to) {
  return toggleFormat(text, from, to, STRIKE);
}

// Returns the change giving the selection the text's color `color` (a light value of palette.json), replacing the
// color of a text's span there, or taking that span away for null. The background's colors are another span, nested.
export function setTextColor(text, from, to, color) {
  return toggleFormat(text, from, to, colorFormat("color", color));
}

export function setBackgroundColor(text, from, to, color) {
  return toggleFormat(text, from, to, colorFormat("background-color", color));
}

// --- Formats of a line ---

// Returns the change making each line of the selection that is not blank a heading of `level` (1 to 6), or a line
// without one when every such line is a heading of that level already, or for `level` 0 (標準).
export function setHeading(text, from, to, level) {
  const range = linesOf(text, from, to);
  const marks = range.lines.map(marksOf);
  const heading = level === 0 ? "" : `${"#".repeat(level)} `;
  const filled = marks.filter((m) => !isBlank(lineOf(m)));
  const taking = level === 0 || filled.every((m) => m.heading === heading);
  const changed = marks.map((m) => (isBlank(lineOf(m)) ? lineOf(m) : lineOf({ ...m, heading: taking ? "" : heading })));
  return changeLines(text, from, to, range, changed);
}

// Returns the kind of the list item marker `list`: `task`, `number`, `bullet`, or null for none.
function listKind(list) {
  if (list === "") return null;
  if (TASK_BOX.test(list)) return "task";
  return NUMBERED.test(list) ? "number" : "bullet";
}

// Returns the change setting the list's marker of `kind` (`bullet` `- `, `number` `1. `, `task` `- [ ] `) on each
// line of the selection that is not blank, replacing a marker of another kind, or taking the markers away when every
// such line has that kind already. Numbers count up from 1 at each indent.
export function toggleList(text, from, to, kind) {
  const range = linesOf(text, from, to);
  const marks = range.lines.map(marksOf);
  const filled = marks.filter((m) => !isBlank(lineOf(m)));
  if (filled.length === 0) return null;
  const taking = filled.every((m) => listKind(m.list) === kind);
  const numbers = new Map(); // indent's width → the last number at it
  const changed = marks.map((m) => {
    if (isBlank(lineOf(m))) return lineOf(m);
    if (taking) return lineOf({ ...m, list: "" });
    const width = m.indent.length;
    for (const indent of numbers.keys()) if (indent > width) numbers.delete(indent);
    const number = (numbers.get(width) ?? 0) + 1;
    numbers.set(width, number);
    const list = kind === "number" ? `${number}. ` : kind === "task" ? "- [ ] " : "- ";
    return lineOf({ ...m, list });
  });
  return changeLines(text, from, to, range, changed);
}

// Returns the change putting a quote's `> ` on each line of the selection (after its indent, before its list's
// marker; `>` alone on a blank line), or taking it away when every line not blank has it.
export function toggleQuote(text, from, to) {
  const range = linesOf(text, from, to);
  const marks = range.lines.map(marksOf);
  const filled = marks.filter((m) => !isBlank(lineOf(m)));
  const taking = filled.length > 0 && filled.every((m) => m.quote !== "");
  const changed = marks.map((m) => {
    if (taking) return lineOf({ ...m, quote: "" }).trimEnd() === "" ? "" : lineOf({ ...m, quote: "" });
    if (m.quote !== "") return lineOf(m);
    return isBlank(lineOf(m)) ? `${m.indent}>` : lineOf({ ...m, quote: "> " });
  });
  return changeLines(text, from, to, range, changed);
}

// Whether each line of the selection that is not blank (the cursor's line for an empty selection) is a list item,
// and there is such a line: where Tab and Shift+Tab indent and outdent.
export function inListItems(text, from, to) {
  const filled = linesOf(text, from, to).lines.filter((line) => !isBlank(line));
  return filled.length > 0 && filled.every((line) => marksOf(line).list !== "");
}

// Returns the list item nearest before the line at `index` of `all` that `wanted(width)` picks by its indent's width,
// looking past deeper lines and stopping at a list item shallower than `limit`: its marks, or null.
function itemBefore(all, index, wanted, limit) {
  for (let i = index - 1; i >= 0; i--) {
    if (isBlank(all[i])) continue;
    const m = marksOf(all[i]);
    const width = m.indent.length;
    if (m.list !== "" && wanted(width)) return m;
    if (m.list !== "" && width < limit) return null;
  }
  return null;
}

// Returns the new indent's width of a line of indent `width` at `index` of `all`, indented by one level: by the width
// of the marker of the list item before it at its indent (CommonMark's indent of the items inside it), 2 if none.
function indentedWidth(all, index, width) {
  const item = itemBefore(all, index, (other) => other === width, width);
  return width + (item === null ? 2 : item.list.match(LIST_MARKER)[0].length);
}

// Returns the new indent's width of a line of indent `width` at `index` of `all`, outdented by one level: the indent
// of the list item before it at a smaller indent, 2 less if none (not below 0).
function outdentedWidth(all, index, width) {
  const item = itemBefore(all, index, (other) => other < width, 0);
  return item === null ? Math.max(0, width - 2) : item.indent.length;
}

// Returns the change moving each line of the selection that is not blank by one level of a list: `newWidth(all,
// index, width)` gives its new indent's width.
function shiftLines(text, from, to, newWidth) {
  const range = linesOf(text, from, to);
  const all = text.split("\n");
  const first = text.slice(0, range.start).split("\n").length - 1;
  const changed = range.lines.map((line, i) => {
    if (isBlank(line)) return line;
    const width = marksOf(line).indent.length;
    return " ".repeat(newWidth(all, first + i, width)) + line.slice(width);
  });
  return changeLines(text, from, to, range, changed);
}

export function indentLines(text, from, to) {
  return shiftLines(text, from, to, indentedWidth);
}

export function outdentLines(text, from, to) {
  return shiftLines(text, from, to, outdentedWidth);
}

// --- Code and links ---

// Returns the change making the selection code: on one line wrapped in `` ` `` (or unwrapped), on several lines
// between lines of ```` ``` ```` (or taken out of them, when the lines just around them, or their first and last
// lines, are such lines).
export function toggleCode(text, from, to) {
  const range = linesOf(text, from, to);
  if (range.lines.length === 1) return toggleInLine(text, from, to, range, CODE);
  const isFence = (line) => line !== undefined && line.trim() === FENCE;
  const all = text.split("\n");
  const first = text.slice(0, range.start).split("\n").length - 1;
  const last = first + range.lines.length - 1;
  if (isFence(all[first - 1]) && isFence(all[last + 1])) {
    const start = range.start - all[first - 1].length - 1;
    const end = range.end + 1 + all[last + 1].length;
    return replaceLines({ start, end }, range.lines);
  }
  if (isFence(range.lines[0]) && isFence(range.lines.at(-1))) return replaceLines(range, range.lines.slice(1, -1));
  return replaceLines(range, [FENCE, ...range.lines, FENCE]);
}

// Returns the change putting a link to `url` in place of the selection: `[text](url)`, its text the selection's (the
// URL's if empty, `[` and `]` escaped), the URL in `<>` when it has spaces or parentheses; the cursor goes after it.
// Returns null for an empty URL.
export function insertLink(text, from, to, url) {
  const target = url.trim();
  if (target === "") return null;
  const label = (text.slice(from, to).replace(/\n/g, " ") || target).replace(/[[\]]/g, "\\$&");
  const written = /[\s()]/.test(target) ? `<${target}>` : target;
  const insert = `[${label}](${written})`;
  const end = from + insert.length;
  return { from, to, insert, selectionFrom: end, selectionTo: end };
}
