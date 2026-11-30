// Builds SVG elements in the page (no library), for the dependency graph.

const SVG = "http://www.w3.org/2000/svg";

// Returns an SVG element with its attributes.
export function svgElement(name, attributes = {}) {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  return element;
}
