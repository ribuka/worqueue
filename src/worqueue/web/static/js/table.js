// The model of a Markdown table that the table dialog edits: read from the lines of a body, written back as lines,
// changed by its rows and columns, and put back into the body's text (in place of the table read, or as a new one).
// A table is {header: [cell], align: [alignment], rows: [[cell]]}: each cell the text shown (`|` and newlines as
// they are), each alignment null, "left", "center" or "right". Every function returns a new table.

// A cell of the delimiter row: its colons tell the alignment.
const DELIMITER_CELL = /^(:?)-+(:?)$/;
// A line break written in a cell: `<br>`, `<br/>` or `<br />`, any case (as the server shows it).
const CELL_BREAK = /<br\s*\/?>/gi;
// The text of the delimiter row's cell for each alignment.
const DELIMITERS = { left: ":---", center: ":---:", right: "---:" };
const PLAIN_DELIMITER = "---";
// The size of a new table: its columns, and its rows under the header.
const NEW_COLUMNS = 3;
const NEW_ROWS = 2;

// Returns the cells of a row of a table, as written: without the outer `|`, split at each `|` not escaped by `\`,
// each without its leading and trailing spaces.
function splitRow(line) {
  let text = line.trim();
  if (text.startsWith("|")) text = text.slice(1);
  if (text.endsWith("|") && !text.endsWith("\\|")) text = text.slice(0, -1);
  const cells = [""];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\" && text[i + 1] === "|") {
      cells[cells.length - 1] += "\\|";
      i++;
    } else if (text[i] === "|") {
      cells.push("");
    } else {
      cells[cells.length - 1] += text[i];
    }
  }
  return cells.map((cell) => cell.trim());
}

// Returns the text of a cell as written: `\|` as `|`, and `<br>` as a newline.
function cellText(written) {
  return written.replaceAll("\\|", "|").replace(CELL_BREAK, "\n");
}

// Returns the alignment of a cell of the delimiter row.
function alignmentOf(cell) {
  const match = DELIMITER_CELL.exec(cell);
  if (match === null) return null;
  const [, left, right] = match;
  if (left && right) return "center";
  if (left) return "left";
  return right ? "right" : null;
}

// Returns `list` with as many items as `length`, those missing `fill`.
function padded(list, length, fill) {
  return [...list, ...Array(length - list.length).fill(fill)];
}

// Returns the table of `lines` (its header, its delimiter row, then its rows). It has as many columns as the
// longest of them: the shorter ones are filled with empty cells (and no alignment), so that no text is lost.
export function parseTable(lines) {
  const [header, delimiter, ...rows] = lines.map(splitRow);
  const width = Math.max(header.length, delimiter.length, ...rows.map((row) => row.length));
  return {
    header: padded(header.map(cellText), width, ""),
    align: padded(delimiter.map(alignmentOf), width, null),
    rows: rows.map((row) => padded(row.map(cellText), width, "")),
  };
}

// Returns the text of a cell to write: trimmed, without `\r`, `|` as `\|` and each newline as `<br>`.
function writtenCell(text) {
  return text.replaceAll("\r", "").trim().replaceAll("|", "\\|").replaceAll("\n", "<br>");
}

// Returns the line of a row: its cells between `| `, ` | ` and ` |`, without aligning their widths.
function rowLine(cells) {
  return `| ${cells.join(" | ")} |`;
}

// Returns the lines of `table`: its header, its delimiter row (`---`, `:---`, `:---:` or `---:`), and its rows.
export function serializeTable(table) {
  return [
    rowLine(table.header.map(writtenCell)),
    rowLine(table.align.map((align) => DELIMITERS[align] ?? PLAIN_DELIMITER)),
    ...table.rows.map((row) => rowLine(row.map(writtenCell))),
  ];
}

// Returns whether two tables are written the same (what the dialog counts as no change).
export function sameTable(a, b) {
  return serializeTable(a).join("\n") === serializeTable(b).join("\n");
}

// Returns a new table: NEW_COLUMNS columns of empty cells, its header and NEW_ROWS rows, without alignments.
export function emptyTable() {
  const empty = () => Array(NEW_COLUMNS).fill("");
  return { header: empty(), align: Array(NEW_COLUMNS).fill(null), rows: Array.from({ length: NEW_ROWS }, empty) };
}

// Returns `list` with its item `from` moved to before the item at `place` (its length for the end), counted in
// `list` as it is.
function moved(list, from, place) {
  const out = [...list];
  const [item] = out.splice(from, 1);
  out.splice(place > from ? place - 1 : place, 0, item);
  return out;
}

// Returns `list` with `item` inserted at `at`.
function inserted(list, at, item) {
  return [...list.slice(0, at), item, ...list.slice(at)];
}

// Returns `list` without its item `index`.
function removed(list, index) {
  return list.filter((_, i) => i !== index);
}

// Returns `table` with an empty row inserted at `at` of its rows (the header is not one of them).
export function addRow(table, at) {
  return { ...table, rows: inserted(table.rows, at, Array(table.header.length).fill("")) };
}

// Returns `table` without its row `index`.
export function removeRow(table, index) {
  return { ...table, rows: removed(table.rows, index) };
}

// Returns `table` with its row `from` moved to before its row `place` (the number of rows for the end).
export function moveRow(table, from, place) {
  return { ...table, rows: moved(table.rows, from, place) };
}

// Returns `table` with an empty column, without alignment, inserted at `at`.
export function addColumn(table, at) {
  return {
    header: inserted(table.header, at, ""),
    align: inserted(table.align, at, null),
    rows: table.rows.map((row) => inserted(row, at, "")),
  };
}

// Returns `table` without its column `index`.
export function removeColumn(table, index) {
  return {
    header: removed(table.header, index),
    align: removed(table.align, index),
    rows: table.rows.map((row) => removed(row, index)),
  };
}

// Returns `table` with its column `from` (its cells and its alignment) moved to before its column `place` (the
// number of columns for the end).
export function moveColumn(table, from, place) {
  return {
    header: moved(table.header, from, place),
    align: moved(table.align, from, place),
    rows: table.rows.map((row) => moved(row, from, place)),
  };
}

// Returns `table` with the alignment of its column `index` set to `align`.
export function alignColumn(table, index, align) {
  return { ...table, align: table.align.map((a, i) => (i === index ? align : a)) };
}

// Returns `table` with the cell at `column` of its header (`row` -1) or of its row `row` set to `text`.
export function setCell(table, row, column, text) {
  const set = (cells) => cells.map((cell, i) => (i === column ? text : cell));
  if (row < 0) return { ...table, header: set(table.header) };
  return { ...table, rows: table.rows.map((cells, i) => (i === row ? set(cells) : cells)) };
}

// Returns the number (from 0) of the line of `text` that holds the character at `offset`.
export function lineAt(text, offset) {
  return text.slice(0, offset).split("\n").length - 1;
}

// Returns the offset in `text` of the start of its line `line` (from 0).
function lineStart(text, line) {
  let offset = 0;
  for (let i = 0; i < line; i++) offset = text.indexOf("\n", offset) + 1;
  return offset;
}

// Returns the change of `text` that puts `lines` in place of its lines from `start` to before `end`: {from, to,
// insert}, the range of characters replaced (the newline after the last line kept) and the text put there.
export function replacement(text, start, end, lines) {
  const count = text.split("\n").length;
  const to = end >= count ? text.length : lineStart(text, end) - 1;
  return { from: lineStart(text, start), to, insert: lines.join("\n") };
}

const isBlank = (line) => line.trim() === "";

// Returns the change of `text` that puts the new table `lines` at its line `line`: in place of that line if it is
// blank, else after it; with an empty line between the table and a line before or after it that is not blank.
export function insertion(text, line, lines) {
  const all = text.split("\n");
  const blank = isBlank(all[line]);
  const before = blank && line > 0 && !isBlank(all[line - 1]);
  const after = line + 1 < all.length && !isBlank(all[line + 1]);
  const table = [...(before ? [""] : []), ...lines, ...(after ? [""] : [])].join("\n");
  if (blank) return replacement(text, line, line + 1, [table]);
  // After a line that is not blank: an empty line first, then the table, from the end of that line.
  const end = line + 1 < all.length ? lineStart(text, line + 1) - 1 : text.length;
  return { from: end, to: end, insert: `\n\n${table}` };
}

// Returns `text` with `change` ({from, to, insert}) made.
export function applyChange(text, { from, to, insert }) {
  return text.slice(0, from) + insert + text.slice(to);
}
