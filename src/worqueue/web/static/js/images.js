// Images of the body of a task: puts those pasted or dropped into the body field of the detail panel's form as
// pending references (`![<alt>](pending-image:<number>)`), keeping their content in base64 until the body is sent
// with them, and shows an image of the body or the history shown to read in the image viewer when it is clicked.

import { EditorView } from "../vendor/codemirror.js";
import { openImageViewer } from "./imageviewer.js";

// The types of images the body takes (the server checks the content too).
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
// The largest image taken, in bytes (as the server).
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
// How an image pasted is named in an error (a dropped one by its file's name).
const PASTED_NAME = "貼り付けた画像";

// Returns the end of the pending reference to image `id` that a body holds, which the server replaces by the
// image's place when it saves the body.
function pendingReference(id) {
  return `](pending-image:${id})`;
}

// The characters of a file's name that Markdown would read as syntax in an image's alt text (brackets would end it or
// make a link; the others emphasis, code, strikethrough, an entity, or an autolink): each is escaped by a backslash.
const MARKDOWN_SYNTAX = /[\\[\]*_`~&<]/g;

// Returns the alt text of a dropped file, as Markdown: its name without the last `.` and what follows, with the
// characters of MARKDOWN_SYNTAX escaped so that the image shows that name as its alt text.
function altOf(name) {
  const dot = name.lastIndexOf(".");
  return (dot > 0 ? name.slice(0, dot) : name).replace(MARKDOWN_SYNTAX, "\\$&");
}

// Returns a Promise of the content of `file` in base64.
function readBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

// Wires the body field `editor` (bodyeditor.js): an image pasted (from the clipboard's files) or dropped is put at its
// selection as a pending reference (several joined by "\n"), which sends an `input` event (the form draws its
// changes). A paste or a drag without files is left to the editor; a dropped file of another type, or an image larger
// than 10MB, is not put and its error is shown by `showError(message)`. Returns {pasteFiles(files), reset(),
// sent(body)}: pasteFiles(files) puts the images of the types taken among `files` (Files) as pasted, returning whether
// there was any (the body field's context menu pastes by it); reset() forgets the images (the numbers start from 1
// again; call it when the form is filled), and sent(body) returns those `body` refers to as `images` takes them
// ([{id, data}]).
export function createImageInput(editor, showError) {
  let images = new Map(); // number (a string) → content in base64
  let next = 1;
  // Counts the resets: images read for an earlier form are dropped.
  let generation = 0;

  // Puts the images of `files` ([{file, alt, name}]) in the body once all are read, those of a wrong type or too
  // large left out with an error.
  async function put(files) {
    const mine = generation;
    const taken = files.filter(({ file, name }) => {
      const error = !IMAGE_TYPES.includes(file.type)
        ? `画像は PNG・JPEG・GIF・WebP にしてください: ${name}`
        : file.size > MAX_IMAGE_BYTES
          ? `画像が大きすぎます（10MB まで）: ${name}`
          : null;
      if (error !== null) showError(error);
      return error === null;
    });
    if (taken.length === 0) return;
    let contents;
    try {
      contents = await Promise.all(taken.map(({ file }) => readBase64(file)));
    } catch (error) {
      showError(error.message);
      return;
    }
    if (mine !== generation) return;
    const references = taken.map(({ alt }, i) => {
      const id = String(next++);
      images.set(id, contents[i]);
      return `![${alt}${pendingReference(id)}`;
    });
    const { from, to } = editor.selection;
    editor.replace(from, to, references.join("\n"));
  }

  // Puts the images of the types taken among `files` as pasted; returns whether there was any.
  function pasteFiles(files) {
    const taken = files.filter((file) => IMAGE_TYPES.includes(file.type));
    if (taken.length === 0) return false;
    put(taken.map((file) => ({ file, alt: "", name: PASTED_NAME })));
    return true;
  }

  // A drag of files would otherwise make the browser open them in place of the page. A handler that returns true
  // keeps the event from the editor's own handling.
  const hasFiles = (event) => event.dataTransfer?.types.includes("Files") ?? false;
  editor.addExtension(
    EditorView.domEventHandlers({
      paste(event) {
        if (!pasteFiles([...(event.clipboardData?.files ?? [])])) return false;
        event.preventDefault();
        return true;
      },
      dragover(event) {
        if (!hasFiles(event)) return false;
        event.preventDefault();
        return true;
      },
      drop(event) {
        if (!hasFiles(event)) return false;
        event.preventDefault();
        put([...event.dataTransfer.files].map((file) => ({ file, alt: altOf(file.name), name: file.name })));
        return true;
      },
    }),
  );

  return {
    pasteFiles,
    reset() {
      images = new Map();
      next = 1;
      generation++;
    },
    sent: (body) =>
      [...images]
        .filter(([id]) => body.includes(pendingReference(id)))
        .map(([id, data]) => ({ id, data })),
  };
}

// Shows an image clicked in `container` (the body or the history shown to read) in the image viewer, or with Ctrl
// (⌘ on a Mac) in a new tab at its own size; an image not loaded does nothing, and one in a link is left to the link.
export function showImagesOnClick(container) {
  container.addEventListener("click", (event) => {
    const image = event.target.closest("img");
    if (image === null || image.closest("a") !== null) return;
    if (!image.complete || image.naturalWidth === 0) return;
    if (event.ctrlKey || event.metaKey) window.open(image.src, "_blank", "noopener");
    else openImageViewer(image.src, image.alt);
  });
}
