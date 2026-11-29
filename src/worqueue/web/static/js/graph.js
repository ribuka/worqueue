// Draws the dependency graph as an SVG built here (no library): one node per task of GET /api/graph, an arrow
// from each dependency to the task that depends on it, columns from left to right by the longest chain of
// dependencies, and the cycles found (their back edges drawn apart and named above the graph).

const SVG = "http://www.w3.org/2000/svg";
const NODE_WIDTH = 220;
const NODE_HEIGHT = 56;
const COLUMN_GAP = 80;
const ROW_GAP = 24;
// Room around the nodes, so that their borders are not cut at the edges of the SVG.
const MARGIN = 8;
// The space between a node's border and its text.
const TEXT_INSET = 10;
const CLOSED_STATUSES = ["done", "canceled"];

// Returns the graph to draw from the answer of GET /api/graph ({tasks, missing}):
// {nodes: [{id, task, column, row, waits, waitedBy}], edges: [{from, to, back}], cycles: [[id, ...]]}.
// The nodes come in their order: the tasks of the queue in queue order, then the others (dependencies out of the
// queue, and those without a file, whose `task` is null) by ID. Edges go from a dependency to the task that depends
// on it, between nodes of the graph. A depth-first walk along the edges, from each node not yet reached in the
// nodes' order (and to the next nodes in that order), finds the back edges (to a node still being walked); each
// gives a cycle: the IDs from its target along the walk to its source, and its target again. A node's column is
// the longest chain of the other edges that ends at it (0 when none does); its row counts the nodes before it in
// its column. `waits` counts its dependencies in the graph that are not closed (those without a file too),
// `waitedBy` the tasks of the graph not closed that depend on it.
export function layoutGraph({ tasks, missing }) {
  const others = [
    ...tasks.filter((task) => task.position === null).map((task) => ({ id: task.id, task })),
    ...missing.map((id) => ({ id, task: null })),
  ].sort((a, b) => a.id - b.id);
  const nodes = [...tasks.filter((task) => task.position !== null).map((task) => ({ id: task.id, task })), ...others];
  const index = new Map(nodes.map((node, i) => [node.id, i]));
  // The nodes each node's edges go to, in the nodes' order.
  const next = nodes.map(() => []);
  nodes.forEach((node, i) => {
    for (const id of new Set(node.task?.depends_on ?? [])) if (index.has(id)) next[index.get(id)].push(i);
  });
  const { back, cycles, finished } = walk(next);
  const column = nodes.map(() => 0);
  for (const from of finished.toReversed()) {
    for (const to of next[from]) if (!back.has(edgeKey(from, to))) column[to] = Math.max(column[to], column[from] + 1);
  }
  const rows = new Map();
  const notClosed = (i) => !CLOSED_STATUSES.includes(nodes[i].task?.status);
  const laidOut = nodes.map((node, i) => {
    const row = rows.get(column[i]) ?? 0;
    rows.set(column[i], row + 1);
    const dependencies = [...new Set(node.task?.depends_on ?? [])].filter((id) => index.has(id));
    return {
      ...node,
      column: column[i],
      row,
      waits: dependencies.filter((id) => notClosed(index.get(id))).length,
      waitedBy: next[i].filter(notClosed).length,
    };
  });
  const edges = next.flatMap((targets, from) =>
    targets.map((to) => ({ from: nodes[from].id, to: nodes[to].id, back: back.has(edgeKey(from, to)) })),
  );
  return { nodes: laidOut, edges, cycles: cycles.map((cycle) => cycle.map((i) => nodes[i].id)) };
}

// Walks `next` (the targets of each node's edges) depth first, from each node not yet reached in order. Returns
// {back, cycles, finished}: the keys of the back edges (edgeKey), the cycle of each back edge as node indexes in
// the order found, and the nodes in the order their walks finished.
function walk(next) {
  const state = next.map(() => "new");
  const path = [];
  const back = new Set();
  const cycles = [];
  const finished = [];
  function visit(from) {
    state[from] = "open";
    path.push(from);
    for (const to of next[from]) {
      if (state[to] === "open") {
        back.add(edgeKey(from, to));
        cycles.push([...path.slice(path.indexOf(to)), to]);
      } else if (state[to] === "new") {
        visit(to);
      }
    }
    path.pop();
    state[from] = "closed";
    finished.push(from);
  }
  next.forEach((_, i) => {
    if (state[i] === "new") visit(i);
  });
  return { back, cycles, finished };
}

// Returns the key of the edge between two node indexes.
const edgeKey = (from, to) => `${from}>${to}`;

// Returns the lines of a node's text: its title and `#<position> · ID <ID> · <status>` (without the position out
// of the queue) with the counts of waitsText, or one line for a dependency without a file.
export function nodeLines(node) {
  if (node.task === null) return [`ID ${node.id}（ファイルなし）`];
  const { task } = node;
  const place = task.position === null ? [] : [`#${task.position}`];
  return [task.title, [...place, `ID ${task.id}`, task.status, ...waitsText(node)].join(" · ")];
}

// Returns the counts of a node that are not 0: `待ち <n>` and `待たれ <n>`.
function waitsText(node) {
  return [
    ...(node.waits > 0 ? [`待ち ${node.waits}`] : []),
    ...(node.waitedBy > 0 ? [`待たれ ${node.waitedBy}`] : []),
  ];
}

// Returns the text of a cycle, e.g. "循環があります: 1 → 2 → 1".
export const cycleText = (cycle) => `循環があります: ${cycle.join(" → ")}`;

// Wires the graph inside `root` once and returns {render(answer)}: `answer` is that of GET /api/graph.
// `onOpen(id)` runs on a click of a node of a task that is not closed.
export function createGraph(root, { onOpen }) {
  const cycles = root.querySelector(".graph-cycles");
  const scroll = root.querySelector(".graph-scroll");
  const empty = root.querySelector(".graph-empty");

  function render(answer) {
    const graph = layoutGraph(answer);
    empty.hidden = graph.nodes.length > 0;
    cycles.replaceChildren(
      ...graph.cycles.map((cycle) => {
        const line = document.createElement("p");
        line.className = "graph-cycle";
        line.textContent = cycleText(cycle);
        return line;
      }),
    );
    const svg = drawSvg(graph, onOpen);
    scroll.replaceChildren(svg);
    // The text is measured once in the page.
    for (const text of svg.querySelectorAll("text")) fitText(text, NODE_WIDTH - 2 * TEXT_INSET);
  }

  return { render };
}

// Returns the top left corner of a node.
function cornerOf(node) {
  return { x: MARGIN + node.column * (NODE_WIDTH + COLUMN_GAP), y: MARGIN + node.row * (NODE_HEIGHT + ROW_GAP) };
}

// Returns an SVG element with its attributes.
function svgElement(name, attributes = {}) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}

// Returns the SVG of a graph of layoutGraph: the arrowheads, the edges (under the nodes), and the nodes.
function drawSvg(graph, onOpen) {
  const columns = Math.max(0, ...graph.nodes.map((node) => node.column + 1));
  const rows = Math.max(0, ...graph.nodes.map((node) => node.row + 1));
  const svg = svgElement("svg", {
    class: "graph-svg",
    width: 2 * MARGIN + Math.max(0, columns * (NODE_WIDTH + COLUMN_GAP) - COLUMN_GAP),
    height: 2 * MARGIN + Math.max(0, rows * (NODE_HEIGHT + ROW_GAP) - ROW_GAP),
  });
  const defs = svgElement("defs");
  defs.append(arrowhead("graph-arrow"), arrowhead("graph-arrow-back"));
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  svg.append(defs, ...graph.edges.map((edge) => drawEdge(edge, byId)), ...graph.nodes.map((n) => drawNode(n, onOpen)));
  return svg;
}

// Returns an arrowhead marker with the ID `id` (its look is in the CSS by that ID).
function arrowhead(id) {
  const marker = svgElement("marker", {
    id,
    viewBox: "0 0 10 10",
    refX: 10,
    refY: 5,
    markerWidth: 8,
    markerHeight: 8,
    orient: "auto-start-reverse",
  });
  marker.append(svgElement("path", { d: "M 0 0 L 10 5 L 0 10 z" }));
  return marker;
}

// Returns one edge: a straight line from the middle of the right side of its source to the middle of the left side
// of its target, with an arrowhead at the end; a back edge is drawn apart (`graph-back`).
function drawEdge(edge, byId) {
  const from = cornerOf(byId.get(edge.from));
  const to = cornerOf(byId.get(edge.to));
  return svgElement("line", {
    class: edge.back ? "graph-edge graph-back" : "graph-edge",
    "data-from": edge.from,
    "data-to": edge.to,
    x1: from.x + NODE_WIDTH,
    y1: from.y + NODE_HEIGHT / 2,
    x2: to.x,
    y2: to.y + NODE_HEIGHT / 2,
    "marker-end": `url(#${edge.back ? "graph-arrow-back" : "graph-arrow"})`,
  });
}

// Returns one node: a rounded box in the color of its status (dashed and faint out of the queue), its lines of
// text (see nodeLines) with the whole of them in its <title>, and its click (none for a closed task or one without
// a file).
function drawNode(node, onOpen) {
  const { x, y } = cornerOf(node);
  const kind = node.task === null ? "graph-missing" : node.task.position === null ? "graph-outside" : "graph-queued";
  const status = node.task === null ? "" : ` status-${node.task.status}`;
  const g = svgElement("g", { class: `graph-node ${kind}${status}`, "data-id": node.id });
  const lines = nodeLines(node);
  const title = svgElement("title");
  title.textContent = lines.join("\n");
  const box = svgElement("rect", { x, y, width: NODE_WIDTH, height: NODE_HEIGHT, rx: 6 });
  const texts = lines.map((line, i) => {
    const middle = lines.length === 1 ? NODE_HEIGHT / 2 : (NODE_HEIGHT * (i + 1)) / 3;
    const text = svgElement("text", {
      class: i === 0 ? "graph-title" : "graph-meta",
      x: x + TEXT_INSET,
      y: y + middle,
      "dominant-baseline": "middle",
    });
    text.textContent = line;
    return text;
  });
  g.append(title, box, ...texts);
  if (node.task !== null && !CLOSED_STATUSES.includes(node.task.status)) {
    g.classList.add("graph-open");
    g.addEventListener("click", () => onOpen(node.id));
  }
  return g;
}

// Cuts the text of an SVG <text> drawn in the page to fit `width`, ending it with "…" when cut.
function fitText(text, width) {
  const whole = text.textContent;
  if (text.getComputedTextLength() <= width) return;
  const chars = Array.from(whole);
  // The most characters that fit before the "…": at least none, fewer than all.
  let low = 0;
  let high = chars.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    text.textContent = `${chars.slice(0, middle).join("")}…`;
    if (text.getComputedTextLength() <= width) low = middle;
    else high = middle - 1;
  }
  text.textContent = `${chars.slice(0, low).join("")}…`;
}
