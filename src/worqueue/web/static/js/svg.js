// Builds SVG elements in the page (no library): the dependency graph and the icons drawn by script.

const SVG = "http://www.w3.org/2000/svg";

// Returns an SVG element with its attributes.
export function svgElement(name, attributes = {}) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}

// The attributes of an icon's svg (as those of the icons in index.html): lines of the text's color, its size set
// by the CSS.
const ICON_ATTRIBUTES = {
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  "stroke-width": "1.5",
  "stroke-linecap": "round",
  "stroke-linejoin": "round",
  "aria-hidden": "true",
};

// Returns the svg of an icon drawn by the paths `paths` (each the `d` of a path), as the icons of index.html.
export function lineIcon(paths) {
  const svg = svgElement("svg", ICON_ATTRIBUTES);
  svg.append(...paths.map((d) => svgElement("path", { d })));
  return svg;
}
