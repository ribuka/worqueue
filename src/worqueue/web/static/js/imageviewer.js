// The image viewer: a dialog over the whole page that shows an image of the body or the history, zoomed and moved
// freely (the wheel, the buttons and keys of its bar, a double click, a drag), and copies it to the clipboard as PNG
// (its button, its context menu, Ctrl+C). It closes on Esc, ×, a click outside the image, or a change of the hash.

const viewer = document.getElementById("image-viewer");
const title = document.getElementById("image-viewer-title");
const stage = document.getElementById("image-viewer-stage");
const image = document.getElementById("image-viewer-image");
const zoomLabel = document.getElementById("image-viewer-zoom");
const copyButton = document.getElementById("image-viewer-copy");
const menu = document.getElementById("image-viewer-menu");
const toast = document.getElementById("image-viewer-toast");

// The scales a step of the buttons and keys and 100 of a wheel's deltaY multiply the scale by.
const ZOOM_STEP = 1.25;
const WHEEL_STEP = 1.1;
// The range of the scale (of the image's own size); the lower end goes down to the fitting scale of a large image.
const MIN_SCALE = 0.1;
const MAX_SCALE = 10;
// How far a press moves before it is a drag, in px.
const DRAG_DISTANCE = 4;
// How long the copy button shows ✓ and the toast shows a failure, in ms.
const COPIED_MS = 2000;
const TOAST_MS = 5000;
const COPY_LABEL = "画像をコピー";
const COPIED_LABEL = "コピーしました";

let size = null; // the image's own {width, height}, once it is decoded
let view = { scale: 1, x: 0, y: 0, fitted: true }; // the scale and the place of its top left corner in the stage
let opening = 0; // counts the openings: a decoding finished after another opening is dropped
let press = null; // the press of the main button on the stage: {id, startX, startY, lastX, lastY, dragging}
let ignoreClick = false; // whether the click ending the last press neither closes the viewer (a drag, a menu closed)
let copiedTimer = null;
let toastTimer = null;

// Shows the image `src` with the alt text `alt` in the viewer, fitted to the screen. While it is open, does nothing.
export function openImageViewer(src, alt) {
  if (viewer.open) return;
  title.textContent = alt;
  viewer.setAttribute("aria-label", alt === "" ? "画像" : alt);
  size = null;
  image.style.visibility = "hidden";
  image.src = src;
  viewer.showModal();
  const current = ++opening;
  image
    .decode()
    .then(() => {
      if (current !== opening || !viewer.open) return;
      size = { width: image.naturalWidth, height: image.naturalHeight };
      fit();
      image.style.visibility = "";
    })
    .catch(() => {});
}

// Returns the stage's size.
function stageSize() {
  return { width: stage.clientWidth, height: stage.clientHeight };
}

// Returns the scale that fits the whole image in the stage, never above its own size.
function fitScale() {
  const stageBox = stageSize();
  return Math.min(1, stageBox.width / size.width, stageBox.height / size.height);
}

// Fits the image in the stage, at its center.
function fit() {
  if (size === null) return;
  view = { scale: fitScale(), x: 0, y: 0, fitted: true };
  constrain();
  render();
}

// Returns the place of an image of `length` px in a stage of `space` px along one axis, from `place`: centered when
// it fits, else kept from moving its edges past the stage's center.
function constrainAxis(place, length, space) {
  if (length <= space) return (space - length) / 2;
  return Math.min(space / 2, Math.max(space / 2 - length, place));
}

// Keeps the image's place in the limits of constrainAxis.
function constrain() {
  const stageBox = stageSize();
  view.x = constrainAxis(view.x, size.width * view.scale, stageBox.width);
  view.y = constrainAxis(view.y, size.height * view.scale, stageBox.height);
}

// Changes the scale to `scale` (kept in its range) around the point (`px`, `py`) of the stage, which stays put.
function zoomTo(scale, px, py) {
  if (size === null) return;
  const next = Math.min(MAX_SCALE, Math.max(Math.min(MIN_SCALE, fitScale()), scale));
  const ratio = next / view.scale;
  view = { scale: next, x: px - (px - view.x) * ratio, y: py - (py - view.y) * ratio, fitted: false };
  constrain();
  render();
}

// Changes the scale to `scale` around the stage's center.
function zoomAtCenter(scale) {
  const stageBox = stageSize();
  zoomTo(scale, stageBox.width / 2, stageBox.height / 2);
}

// Returns the place of the event `event` in the stage.
function stagePoint(event) {
  const box = stage.getBoundingClientRect();
  return { x: event.clientX - box.left, y: event.clientY - box.top };
}

// Moves the image by (`dx`, `dy`) in the limits of constrainAxis; it stays fitted if it did not move.
function moveBy(dx, dy) {
  const before = { x: view.x, y: view.y };
  view.x += dx;
  view.y += dy;
  constrain();
  if (view.x !== before.x || view.y !== before.y) view.fitted = false;
  render();
}

// Draws the image at the scale and place of `view`, with the scale in the bar.
function render() {
  image.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
  zoomLabel.textContent = `${Math.round(view.scale * 100)}%`;
  const stageBox = stageSize();
  const wider = size.width * view.scale > stageBox.width || size.height * view.scale > stageBox.height;
  stage.classList.toggle("movable", wider);
}

// Opens the image in a new tab, at its own size.
function openInTab() {
  window.open(image.src, "_blank", "noopener");
}

// Returns a Promise of the image `src` as PNG: the file as it is if it is PNG, else drawn on a canvas (the first frame
// of an animated GIF).
async function pngOf(src) {
  const response = await fetch(src);
  if (!response.ok) throw new Error(`画像を読めません（${response.status}）`);
  const blob = await response.blob();
  if (blob.type === "image/png") return blob;
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  canvas.getContext("2d").drawImage(bitmap, 0, 0);
  return new Promise((resolve, reject) =>
    canvas.toBlob((png) => (png === null ? reject(new Error("PNG にできません")) : resolve(png)), "image/png"),
  );
}

// Copies the image to the clipboard as PNG; shows ✓ on the copy button or the failure in the toast. The clipboard is
// written at once with a Promise of the image, so that reading the image does not end the user's activation.
function copyImage() {
  closeMenu();
  let written;
  try {
    written = navigator.clipboard.write([new ClipboardItem({ "image/png": pngOf(image.src) })]);
  } catch (error) {
    written = Promise.reject(error);
  }
  const current = opening;
  written.then(
    () => current === opening && viewer.open && showCopied(),
    (error) => current === opening && viewer.open && showToast(`コピーできませんでした: ${error.message}`),
  );
}

// Shows ✓ on the copy button for COPIED_MS.
function showCopied() {
  clearTimeout(copiedTimer);
  setCopyLabel(COPIED_LABEL);
  copyButton.classList.add("copied");
  copiedTimer = setTimeout(resetCopied, COPIED_MS);
}

// Puts the copy button back.
function resetCopied() {
  clearTimeout(copiedTimer);
  copyButton.classList.remove("copied");
  setCopyLabel(COPY_LABEL);
}

// Names the copy button `label`.
function setCopyLabel(label) {
  copyButton.setAttribute("aria-label", label);
  copyButton.title = label;
}

// Shows `message` in the toast for TOAST_MS.
function showToast(message) {
  clearTimeout(toastTimer);
  toast.textContent = message;
  toast.hidden = false;
  toastTimer = setTimeout(hideToast, TOAST_MS);
}

// Hides the toast.
function hideToast() {
  clearTimeout(toastTimer);
  toast.hidden = true;
}

// Opens the context menu at (`x`, `y`) of the screen, moved inside it if it would stick out.
function openMenu(x, y) {
  menu.hidden = false;
  menu.style.left = `${Math.max(0, Math.min(x, window.innerWidth - menu.offsetWidth))}px`;
  menu.style.top = `${Math.max(0, Math.min(y, window.innerHeight - menu.offsetHeight))}px`;
}

// Closes the context menu.
function closeMenu() {
  menu.hidden = true;
}

// Starts a press of the main button on the stage; a press while the menu is open only closes the menu.
function startPress(event) {
  ignoreClick = !menu.hidden;
  closeMenu();
  if (event.button !== 0) return;
  press = {
    id: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    lastX: event.clientX,
    lastY: event.clientY,
    dragging: false,
  };
}

// Moves the image with the press, once it has moved DRAG_DISTANCE. A press whose button was released outside the
// stage before it became a drag (its pointerup did not reach the stage) ends here.
function movePress(event) {
  if (press === null || event.pointerId !== press.id || size === null) return;
  if ((event.buttons & 1) === 0) {
    endPress(event);
    return;
  }
  if (!press.dragging) {
    if (Math.hypot(event.clientX - press.startX, event.clientY - press.startY) < DRAG_DISTANCE) return;
    press.dragging = true;
    ignoreClick = true;
    stage.setPointerCapture(press.id);
    stage.classList.add("dragging");
  }
  moveBy(event.clientX - press.lastX, event.clientY - press.lastY);
  press.lastX = event.clientX;
  press.lastY = event.clientY;
}

// Ends the press.
function endPress(event) {
  if (press === null || event.pointerId !== press.id) return;
  press = null;
  stage.classList.remove("dragging");
}

// Zooms with the wheel (a pinch of a trackpad comes as a wheel with ctrlKey) around the pointer.
function zoomByWheel(event) {
  event.preventDefault();
  closeMenu();
  if (size === null) return;
  const point = stagePoint(event);
  zoomTo(view.scale * WHEEL_STEP ** (-event.deltaY / 100), point.x, point.y);
}

// The keys of the viewer: + and = zoom in, - out, 0 fits, Ctrl+C (⌘+C) copies.
function onKey(event) {
  if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "c") {
    event.preventDefault();
    copyImage();
    return;
  }
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  const actions = {
    "+": () => zoomAtCenter(view.scale * ZOOM_STEP),
    "=": () => zoomAtCenter(view.scale * ZOOM_STEP),
    "-": () => zoomAtCenter(view.scale / ZOOM_STEP),
    0: fit,
  };
  const action = actions[event.key];
  if (action === undefined) return;
  event.preventDefault();
  action();
}

// Puts the viewer back as before it was opened: no menu, toast, ✓, or press.
function reset() {
  opening++;
  closeMenu();
  hideToast();
  resetCopied();
  press = null;
  stage.classList.remove("dragging");
}

document.getElementById("image-viewer-zoom-in").addEventListener("click", () => zoomAtCenter(view.scale * ZOOM_STEP));
document.getElementById("image-viewer-zoom-out").addEventListener("click", () => zoomAtCenter(view.scale / ZOOM_STEP));
zoomLabel.addEventListener("click", () => zoomAtCenter(1));
document.getElementById("image-viewer-fit").addEventListener("click", fit);
copyButton.addEventListener("click", copyImage);
document.getElementById("image-viewer-open").addEventListener("click", openInTab);
document.getElementById("image-viewer-close").addEventListener("click", () => viewer.close());
menu.addEventListener("click", (event) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "copy") copyImage();
  if (action === "open") {
    closeMenu();
    openInTab();
  }
});

stage.addEventListener("pointerdown", startPress);
stage.addEventListener("pointermove", movePress);
stage.addEventListener("pointerup", endPress);
stage.addEventListener("pointercancel", endPress);
stage.addEventListener("wheel", zoomByWheel, { passive: false });
// A click outside the image closes the viewer, unless the press was a drag or closed the menu.
stage.addEventListener("click", (event) => {
  if (ignoreClick || event.target === image) return;
  viewer.close();
});
image.addEventListener("dblclick", (event) => {
  if (size === null) return;
  if (!view.fitted) {
    fit();
    return;
  }
  const point = stagePoint(event);
  zoomTo(1, point.x, point.y);
});
image.addEventListener("dragstart", (event) => event.preventDefault());

viewer.addEventListener("pointerdown", (event) => {
  if (!menu.hidden && !menu.contains(event.target) && !stage.contains(event.target)) closeMenu();
});
viewer.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  if (event.target === image) openMenu(event.clientX, event.clientY);
  else closeMenu();
});
// On the document: a click on the stage or the image (neither takes the focus) leaves the focus on the body.
document.addEventListener("keydown", (event) => {
  if (viewer.open) onKey(event);
});
// Esc closes the menu if it is open, else the viewer.
viewer.addEventListener("cancel", (event) => {
  if (menu.hidden) return;
  event.preventDefault();
  closeMenu();
});
viewer.addEventListener("close", reset);

// A change of the hash (such as the browser's back) changes what is behind the viewer, so it closes the viewer.
window.addEventListener("hashchange", () => {
  if (viewer.open) viewer.close();
});
// A fitted image is fitted again to the new size of the screen; another one is kept in the limits.
window.addEventListener("resize", () => {
  if (!viewer.open || size === null) return;
  if (view.fitted) {
    fit();
    return;
  }
  constrain();
  render();
});
