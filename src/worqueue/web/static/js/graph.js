// Draws the dependency graph as an SVG built here (no library) from GET /api/graph: an arrow from each dependency
// to the task that depends on it, the tasks with any arrow in groups of connected tasks stacked from the top, each
// laid out in columns from left to right by the longest chain of dependencies, its columns ordered to cut the
// crossings and its arrows passing between the columns as curves; the tasks without any arrow in one line below the
// graph; and the cycles found (their back edges drawn apart and named above the graph). Hovering a node lights its
// chain of dependencies and dependents.

import { isClosed } from "./status.js";
import { svgElement } from "./svg.js";

const NODE_WIDTH = 200;
const NODE_HEIGHT = 52;
const COLUMN_GAP = 72;
// Room around the nodes, so that their borders are not cut at the edges of the SVG.
const MARGIN = 12;
// The space between two groups stacked, and the room above a group with a back edge for its arcs.
const GROUP_GAP = 36;
// The space between two points (of arrows across columns) of a column, and between it and a node, or two nodes.
const POINT_GAP = 10;
const NODE_GAP = 18;
// The sweeps that order the columns, and those that move the elements of the columns up and down.
const ORDER_SWEEPS = 6;
const PLACE_SWEEPS = 8;
// The space between a node's left side and its text, and between its sides and the text cut.
const TEXT_LEFT = 12;
const TEXT_INSET = 10;
// The middles of a node's two lines of text, from its top.
const LINE_MIDDLES = [19, 37];
// How far the control points of a back edge's arc go out of its nodes, and above them.
const BACK_REACH = 60;
const BACK_RISE = 30;

// Returns the graph to draw from the answer of GET /api/graph ({tasks, missing}):
// {nodes: [{id, task, x, y, waits, waitedBy}], edges: [{from, to, back, points}], isolated: [{id, task, waits,
// waitedBy}], cycles: [[id, ...]], width, height}.
// The order of the nodes: the tasks of the queue in queue order, then the others (dependencies out of the queue,
// and those without a file, whose `task` is null) by ID. Edges go from a dependency to the task that depends on it,
// between nodes of the graph. A depth-first walk along the edges, from each node not yet reached in that order (and
// to the next nodes in that order), finds the back edges (to a node still being walked); each gives a cycle: the
// IDs from its target along the walk to its source, and its target again. A node's column is the longest chain of
// the other edges that ends at it (0 when none does). `waits` counts its dependencies in the graph that are not
// closed (those without a file too), `waitedBy` the tasks of the graph not closed that depend on it.
// `nodes` are those with an edge, `x` and `y` the top left corner of their box in the SVG (see layoutGroup);
// `isolated` the others, in the order of the nodes. `points` of an edge are where it passes (see layoutGroup), and
// `width` and `height` the SVG's size.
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
  const isBack = (from, to) => back.has(edgeKey(from, to));
  const column = nodes.map(() => 0);
  for (const from of finished.toReversed()) {
    for (const to of next[from]) if (!isBack(from, to)) column[to] = Math.max(column[to], column[from] + 1);
  }
  const counted = withWaits(nodes, next, index);
  const { corners, points, width, height } = layoutGroups(groupsOf(next), { next, isBack, column });
  const edges = next.flatMap((targets, from) =>
    targets.map((to) => ({
      from: nodes[from].id,
      to: nodes[to].id,
      back: isBack(from, to),
      points: points.get(edgeKey(from, to)),
    })),
  );
  return {
    nodes: [...corners].map(([i, corner]) => ({ ...counted[i], ...corner })),
    edges,
    isolated: counted.filter((_, i) => !corners.has(i)),
    cycles: cycles.map((cycle) => cycle.map((i) => nodes[i].id)),
    width,
    height,
  };
}

// Returns the nodes with `waits` and `waitedBy` (see layoutGraph).
function withWaits(nodes, next, index) {
  const notClosed = (i) => !isClosed(nodes[i].task?.status);
  return nodes.map((node, i) => {
    const dependencies = [...new Set(node.task?.depends_on ?? [])].filter((id) => index.has(id));
    return {
      ...node,
      waits: dependencies.filter((id) => notClosed(index.get(id))).length,
      waitedBy: next[i].filter(notClosed).length,
    };
  });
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

// Returns the groups of the nodes with an edge (back edges too): those connected by the edges, whatever their
// direction. Each group lists its nodes in their order, and the groups come in the order of their first node.
function groupsOf(next) {
  const parent = next.map((_, i) => i);
  const root = (i) => {
    while (parent[i] !== i) {
      parent[i] = parent[parent[i]];
      i = parent[i];
    }
    return i;
  };
  const linked = new Set();
  next.forEach((targets, from) => {
    for (const to of targets) {
      linked.add(from).add(to);
      parent[root(to)] = root(from);
    }
  });
  const groups = new Map();
  next.forEach((_, i) => {
    if (!linked.has(i)) return;
    const key = root(i);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(i);
  });
  return [...groups.values()];
}

// Returns the left side of a column in the SVG.
const columnX = (column) => MARGIN + column * (NODE_WIDTH + COLUMN_GAP);

// Lays out the groups stacked from the top, GROUP_GAP apart (and GROUP_GAP more above a group with a back edge),
// each by layoutGroup. Returns {corners, points, width, height}: the top left corner of each node's box by its
// index, the points of each edge by edgeKey, and the size of the SVG.
function layoutGroups(groups, graph) {
  const corners = new Map();
  const points = new Map();
  let top = MARGIN;
  let right = 0;
  for (const members of groups) {
    const group = layoutGroup(members, graph);
    if (group.hasBack) top += GROUP_GAP;
    for (const [i, { x, y }] of group.corners) {
      corners.set(i, { x, y: top + y });
      right = Math.max(right, x + NODE_WIDTH);
    }
    for (const [key, list] of group.points) points.set(key, list.map(([x, y]) => [x, top + y]));
    top += group.height + GROUP_GAP;
  }
  return { corners, points, width: right + MARGIN, height: top - GROUP_GAP + MARGIN };
}

// Lays out one group in its columns, with its y from its top. Returns {corners, points, height, hasBack}.
// Each edge that is not a back edge gets a point (of no height) in each column between its ends, ordered with the
// nodes of that column (see orderColumns) and moved up and down with them (see placeColumns). It passes from the
// middle of its source's right side, through each point (from the left side of the point's column to its right
// side), to the middle of its target's left side. A back edge goes straight from the one to the other (drawn as an
// arc above them: see edgePath).
function layoutGroup(members, { next, isBack, column }) {
  const { elements, columns, chains } = elementsOf(members, { next, isBack, column });
  orderColumns(columns);
  placeColumns(columns, elements);
  const height = Math.max(...elements.map((element) => element.y + element.height));
  const middle = (element) => element.y + element.height / 2;
  const corners = new Map();
  for (const element of elements) {
    if (element.node !== null) corners.set(element.node, { x: columnX(element.column), y: element.y });
  }
  const points = new Map();
  for (const { key, chain } of chains) {
    const [source, ...rest] = chain;
    const target = rest.pop();
    points.set(key, [
      [columnX(source.column) + NODE_WIDTH, middle(source)],
      ...rest.flatMap((point) => [
        [columnX(point.column), middle(point)],
        [columnX(point.column) + NODE_WIDTH, middle(point)],
      ]),
      [columnX(target.column), middle(target)],
    ]);
  }
  return { corners, points, height, hasBack: chains.some((chain) => chain.back) };
}

// Returns {elements, columns, chains} of a group: its elements (its nodes, then the points of its edges across
// columns, in the order made: by their edge's source in the nodes' order, then by `next`), each column's elements
// in that order, and each edge's chain of elements by edgeKey (with `back` for a back edge). An element is
// {node (its index, or null for a point), column, height, before, after}: `before` and `after` the elements it is
// linked to in the columns on its left and right, by the edges that are not back edges.
function elementsOf(members, { next, isBack, column }) {
  const byNode = new Map(
    members.map((i) => [i, { node: i, column: column[i], height: NODE_HEIGHT, before: [], after: [] }]),
  );
  const elements = [...byNode.values()];
  const chains = [];
  for (const from of members) {
    for (const to of next[from]) {
      const key = edgeKey(from, to);
      if (isBack(from, to)) {
        chains.push({ key, back: true, chain: [byNode.get(from), byNode.get(to)] });
        continue;
      }
      const chain = [byNode.get(from)];
      for (let at = column[from] + 1; at < column[to]; at += 1) {
        const point = { node: null, column: at, height: 0, before: [], after: [] };
        elements.push(point);
        chain.push(point);
      }
      chain.push(byNode.get(to));
      chain.slice(1).forEach((element, k) => {
        chain[k].after.push(element);
        element.before.push(chain[k]);
      });
      chains.push({ key, back: false, chain });
    }
  }
  const columns = Array.from({ length: Math.max(...elements.map((element) => element.column)) + 1 }, () => []);
  for (const element of elements) columns[element.column].push(element);
  return { elements, columns, chains };
}

// Orders each column to cut the crossings: ORDER_SWEEPS sweeps, from left to right then from right to left in turn,
// each sorting a column by the mean place (from 0, in its column) of its elements' links in the column it comes from
// (an element without any keeps its place), stably, and setting the places at once.
function orderColumns(columns) {
  const setPlaces = (list) => list.forEach((element, place) => Object.assign(element, { place }));
  for (const list of columns) setPlaces(list);
  const mean = (element, side) => {
    const linked = element[side];
    if (linked.length === 0) return element.place;
    return linked.reduce((sum, other) => sum + other.place, 0) / linked.length;
  };
  for (let sweep = 0; sweep < ORDER_SWEEPS; sweep += 1) {
    const side = sweep % 2 === 0 ? "before" : "after";
    const order = sweep % 2 === 0 ? columns : columns.toReversed();
    for (const list of order) {
      const sorted = list.map((element) => [element, mean(element, side)]).sort((a, b) => a[1] - b[1]);
      sorted.forEach(([element], place) => {
        list[place] = element;
      });
      setPlaces(list);
    }
  }
}

// Returns the space between two elements next to each other in a column.
const gapBetween = (a, b) => (a.node === null && b.node === null ? POINT_GAP : NODE_GAP);

// Sets the `y` (from the top) of each element: each column packed from the top, then PLACE_SWEEPS sweeps, from the
// second column from the left rightwards, then from the second from the right leftwards, in turn, each moving a
// column's elements toward the mean middle of their links in the column it comes from (see settleColumn); last, all
// moved so that the top of the highest is 0.
function placeColumns(columns, elements) {
  for (const list of columns) {
    let y = 0;
    list.forEach((element, k) => {
      if (k > 0) y += gapBetween(list[k - 1], element);
      element.y = y;
      y += element.height;
    });
  }
  const middle = (element) => element.y + element.height / 2;
  for (let sweep = 0; sweep < PLACE_SWEEPS; sweep += 1) {
    const side = sweep % 2 === 0 ? "before" : "after";
    const order = (sweep % 2 === 0 ? columns : columns.toReversed()).slice(1);
    for (const list of order) {
      settleColumn(list, (element) => {
        const linked = element[side];
        if (linked.length === 0) return element.y;
        return linked.reduce((sum, other) => sum + middle(other), 0) / linked.length - element.height / 2;
      });
    }
  }
  const top = Math.min(...elements.map((element) => element.y));
  for (const element of elements) element.y -= top;
}

// Moves the elements of a column to the tops `wanted(element)` gives, keeping their order and the gaps: from the
// top, each at its wish or below the one above it, whichever is lower; then from the bottom, each no lower than the
// one below it allows.
function settleColumn(list, wanted) {
  const tops = list.map(wanted);
  list.forEach((element, k) => {
    const above = list[k - 1];
    element.y = k === 0 ? tops[k] : Math.max(tops[k], above.y + above.height + gapBetween(above, element));
  });
  for (let k = list.length - 2; k >= 0; k -= 1) {
    const below = list[k + 1];
    list[k].y = Math.min(list[k].y, below.y - gapBetween(list[k], below) - list[k].height);
  }
}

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
// `onOpen(id)` runs on a click of a node of a task with a file (closed ones too), and of a task without
// dependencies in the line below the graph.
export function createGraph(root, { onOpen }) {
  const cycles = root.querySelector(".graph-cycles");
  const scroll = root.querySelector(".graph-scroll");
  const noEdges = root.querySelector(".graph-no-edges");
  const isolated = root.querySelector(".graph-isolated");
  const empty = root.querySelector(".graph-empty");

  function render(answer) {
    const graph = layoutGraph(answer);
    const hasTasks = graph.nodes.length + graph.isolated.length > 0;
    empty.hidden = hasTasks;
    scroll.hidden = graph.edges.length === 0;
    noEdges.hidden = !hasTasks || graph.edges.length > 0;
    isolated.hidden = graph.isolated.length === 0;
    isolated.replaceChildren(...isolatedLine(graph.isolated, onOpen));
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

// Returns the content of the line of the tasks without dependencies: `依存関係の無いタスク（<n> 件）: ` and a
// button `#<position> <title>` for each, apart by `、`, that opens it.
function isolatedLine(nodes, onOpen) {
  const buttons = nodes.map((node) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "link-button graph-isolated-task";
    button.dataset.id = String(node.id);
    button.textContent = `#${node.task.position} ${node.task.title}`;
    button.addEventListener("click", () => onOpen(node.id));
    return button;
  });
  return [`依存関係の無いタスク（${nodes.length} 件）: `, ...buttons.flatMap((button, k) => (k > 0 ? ["、", button] : [button]))];
}

// Returns the SVG of a graph of layoutGraph: the arrowheads, the edges (under the nodes), and the nodes, with the
// lighting of a hovered node's chain (see lightChain).
function drawSvg(graph, onOpen) {
  const svg = svgElement("svg", { class: "graph-svg", width: graph.width, height: graph.height });
  const defs = svgElement("defs");
  defs.append(arrowhead("graph-arrow"), arrowhead("graph-arrow-back"));
  const edges = graph.edges.map(drawEdge);
  const nodes = graph.nodes.map((node) => drawNode(node, onOpen));
  for (const g of nodes) {
    g.addEventListener("mouseenter", () => lightChain(svg, graph.edges, Number(g.dataset.id)));
    g.addEventListener("mouseleave", () => svg.classList.remove("graph-focus"));
  }
  svg.append(defs, ...edges, ...nodes);
  return svg;
}

// Lights the chain of a node in the SVG (`graph-focus` on it): `graph-lit` on the nodes reached from it against the
// edges (what it waits for), along them (what waits for it), and itself, and on the edges between two of them; off
// the others.
function lightChain(svg, edges, id) {
  const reach = (from, to) => {
    const reached = new Set([id]);
    const queue = [id];
    while (queue.length > 0) {
      const at = queue.shift();
      for (const edge of edges) {
        if (edge[from] === at && !reached.has(edge[to])) {
          reached.add(edge[to]);
          queue.push(edge[to]);
        }
      }
    }
    return reached;
  };
  const chain = new Set([...reach("to", "from"), ...reach("from", "to")]);
  svg.classList.add("graph-focus");
  for (const g of svg.querySelectorAll(".graph-node")) g.classList.toggle("graph-lit", chain.has(Number(g.dataset.id)));
  for (const path of svg.querySelectorAll(".graph-edge")) {
    const lit = chain.has(Number(path.dataset.from)) && chain.has(Number(path.dataset.to));
    path.classList.toggle("graph-lit", lit);
  }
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

// Returns one edge, a path with an arrowhead at its end (see edgePath); a back edge is drawn apart (`graph-back`).
function drawEdge(edge) {
  return svgElement("path", {
    class: edge.back ? "graph-edge graph-back" : "graph-edge",
    "data-from": edge.from,
    "data-to": edge.to,
    d: edgePath(edge),
    "marker-end": `url(#${edge.back ? "graph-arrow-back" : "graph-arrow"})`,
  });
}

// Returns the `d` of an edge. Through its points: a straight line between two at the same y, otherwise a cubic
// Bézier curve level at both (its control points `dx` = max(20, half the way across) after the one and before the
// other). A back edge: an arc from its first point to its last over both (control points BACK_REACH out of them,
// BACK_RISE above the higher).
function edgePath({ back, points }) {
  const [[x1, y1], ...rest] = points;
  if (back) {
    const [x2, y2] = rest.at(-1);
    const top = Math.min(y1, y2) - BACK_RISE;
    return `M ${x1} ${y1} C ${x1 + BACK_REACH} ${top}, ${x2 - BACK_REACH} ${top}, ${x2} ${y2}`;
  }
  const steps = rest.map(([x2, y2], k) => {
    const [x0, y0] = points[k];
    if (y0 === y2) return `L ${x2} ${y2}`;
    const dx = Math.max(20, (x2 - x0) / 2);
    return `C ${x0 + dx} ${y0}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  });
  return `M ${x1} ${y1} ${steps.join(" ")}`;
}

// Returns one node: a rounded box (dashed and faint out of the queue) with a bar of the color of its status at its
// left, its lines of text (see nodeLines) with the whole of them in its <title>, and its click (none for
// a dependency without a file).
function drawNode(node, onOpen) {
  const { x, y } = node;
  const kind = node.task === null ? "graph-missing" : node.task.position === null ? "graph-outside" : "graph-queued";
  const status = node.task === null ? "" : ` status-${node.task.status}`;
  const g = svgElement("g", { class: `graph-node ${kind}${status}`, "data-id": node.id });
  const lines = nodeLines(node);
  const title = svgElement("title");
  title.textContent = lines.join("\n");
  const box = svgElement("rect", { x, y, width: NODE_WIDTH, height: NODE_HEIGHT, rx: 8 });
  const bar = svgElement("rect", { class: "graph-bar", x, y, width: 4, height: NODE_HEIGHT, rx: 2 });
  const texts = lines.map((line, i) => {
    const middle = lines.length === 1 ? NODE_HEIGHT / 2 : LINE_MIDDLES[i];
    const text = svgElement("text", {
      class: i === 0 ? "graph-title" : "graph-meta",
      x: x + TEXT_LEFT,
      y: y + middle,
      "dominant-baseline": "middle",
    });
    text.textContent = line;
    return text;
  });
  g.append(title, box, bar, ...texts);
  if (node.task !== null) {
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
