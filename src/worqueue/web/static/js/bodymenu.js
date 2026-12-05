// The context menu of the body fields of the detail panels' forms (`#body-menu`, one for the page): cut, copy, paste
// (images, the HTML made Markdown, or the plain text), paste as plain text, and select all, by the asynchronous
// clipboard API, in place of the browser's menu (which Shift+right click still shows).

import { htmlToMarkdown, pasteText } from "./richpaste.js";

const menu = document.getElementById("body-menu");
// The body field the menu was opened on last: only its items run (each body field wires the same menu).
let openedOn = null;

// Returns a Promise of the files of the image types of the clipboard's `items` (ClipboardItems) and their HTML and
// plain text (empty when they have none): {files, html, text}.
async function readItems(items) {
  const files = [];
  let html = "";
  let text = "";
  for (const item of items) {
    for (const type of item.types) {
      if (type.startsWith("image/")) files.push(new File([await item.getType(type)], "", { type }));
      else if (type === "text/html" && html === "") html = await (await item.getType(type)).text();
      else if (type === "text/plain" && text === "") text = await (await item.getType(type)).text();
    }
  }
  return { files, html, text };
}

// Wires the menu to the body field `editor` (bodyeditor.js), whose images are pasted by `images` (images.js's
// createImageInput); an error of the clipboard is shown by `showError(message)`. Returns {reset()}, which closes the
// menu and drops the items still reading or writing the clipboard (call it when the form is filled or the panel
// closes: the body field then holds another body).
export function createBodyMenu(editor, images, showError) {
  const { view } = editor;
  const item = (action) => menu.querySelector(`[data-action="${action}"]`);
  const selected = () => {
    const { from, to } = editor.selection;
    return { from, to, text: view.state.sliceDoc(from, to) };
  };
  const readFailed = (error) => showError(`クリップボードを読めませんでした: ${error.message}`);
  const writeFailed = (error) => showError(`クリップボードに書けませんでした: ${error.message}`);
  // Counts the resets: an item whose clipboard was read or written for an earlier form changes nothing.
  let generation = 0;

  function close() {
    menu.hidden = true;
  }

  // Opens the menu at (`x`, `y`) of the screen, moved inside it if it would stick out.
  function open(x, y) {
    const empty = editor.selection.from === editor.selection.to;
    item("cut").disabled = empty;
    item("copy").disabled = empty;
    openedOn = editor;
    menu.hidden = false;
    menu.style.left = `${Math.max(0, Math.min(x, window.innerWidth - menu.offsetWidth))}px`;
    menu.style.top = `${Math.max(0, Math.min(y, window.innerHeight - menu.offsetHeight))}px`;
  }

  // Each item is called with `current()`, which tells whether the form is still the one it started on.
  const actions = {
    async cut(current) {
      const { from, to, text } = selected();
      try {
        await navigator.clipboard.writeText(text);
      } catch (error) {
        writeFailed(error);
        return;
      }
      if (current() && view.state.sliceDoc(from, to) === text) editor.replace(from, to, "");
    },
    async copy() {
      try {
        await navigator.clipboard.writeText(selected().text);
      } catch (error) {
        writeFailed(error);
      }
    },
    async paste(current) {
      let read;
      try {
        read = await readItems(await navigator.clipboard.read());
      } catch (error) {
        readFailed(error);
        return;
      }
      if (!current() || images.pasteFiles(read.files)) return;
      const text = htmlToMarkdown(read.html) || read.text;
      if (text !== "") pasteText(editor, text);
    },
    async plain(current) {
      let text;
      try {
        text = await navigator.clipboard.readText();
      } catch (error) {
        readFailed(error);
        return;
      }
      if (current() && text !== "") pasteText(editor, text);
    },
    selectAll() {
      view.dispatch({ selection: { anchor: 0, head: view.state.doc.length } });
    },
  };

  view.dom.addEventListener("contextmenu", (event) => {
    if (event.shiftKey) {
      close();
      return;
    }
    event.preventDefault();
    // A right click outside the selection moves the cursor there; one inside keeps the selection.
    const at = view.posAtCoords({ x: event.clientX, y: event.clientY });
    const { from, to } = editor.selection;
    if (at !== null && (at < from || at > to)) view.dispatch({ selection: { anchor: at } });
    editor.focus();
    open(event.clientX, event.clientY);
  });
  // A press on the menu keeps the focus in the editor (which would otherwise close it).
  menu.addEventListener("mousedown", (event) => event.preventDefault());
  menu.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action]");
    if (button === null || button.disabled || openedOn !== editor) return;
    close();
    editor.focus();
    const mine = generation;
    actions[button.dataset.action](() => mine === generation);
  });
  document.addEventListener(
    "pointerdown",
    (event) => {
      if (!menu.hidden && !menu.contains(event.target)) close();
    },
    true,
  );
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !menu.hidden) {
      event.preventDefault();
      close();
    }
  });
  document.addEventListener("wheel", close, { capture: true, passive: true });
  view.contentDOM.addEventListener("blur", close);

  return {
    reset() {
      generation++;
      close();
    },
  };
}
