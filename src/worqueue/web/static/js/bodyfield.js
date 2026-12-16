// Makes the body field of an edit form (the task's and the note's detail panel): the editor (bodyeditor.js) with its
// format bar (formatbar.js), its images pasted or dropped (images.js), its paste with formats (richpaste.js), and its
// context menu (bodymenu.js), wired in the order their handlers must run.

import { createBodyEditor } from "./bodyeditor.js";
import { createBodyMenu } from "./bodymenu.js";
import { createFormatBar } from "./formatbar.js";
import { createImageInput } from "./images.js";
import { wireRichPaste } from "./richpaste.js";

// Makes the body field in `host` (an empty element) with its format bar in `bar` (an empty `.format-bar`), named by the
// element of ID `label`; an error (of an image or the clipboard) is shown by `showError(message)`. Returns {editor,
// images, menu, tableButton, focusAtStart}: the editor (createBodyEditor), its images (createImageInput), its context
// menu (createBodyMenu), the format bar's table button, which bodytables.js wires, and focusAtStart() (see below).
export function createBodyField({ host, bar, label, showError }) {
  const editor = createBodyEditor(host, { label });
  const tableButton = createFormatBar(bar, editor, host);
  // The images' paste is added first: the editor runs the handlers of a paste in the order they were added.
  const images = createImageInput(editor, showError);
  wireRichPaste(editor);
  const menu = createBodyMenu(editor, images, showError);

  // Puts the cursor at the start of the body and the focus in the editor, then scrolls the detail panel to show the
  // field (`.body-field`), as `scrollIntoView({block: "nearest"})` would, but with its top first: below the panel's
  // heading's row (.detail-head), which sticks at the panel's top and would cover it, even when the field is taller than
  // the panel. The editor's focus does not scroll (CodeMirror focuses with preventScroll).
  function focusAtStart() {
    editor.view.dispatch({ selection: { anchor: 0 } });
    editor.focus();
    const panel = host.closest(".detail");
    const field = host.closest(".body-field").getBoundingClientRect();
    const shownTop = panel.querySelector(".detail-head").getBoundingClientRect().bottom;
    const shownBottom = panel.getBoundingClientRect().top + panel.clientTop + panel.clientHeight;
    const above = field.top - shownTop;
    if (above < 0) panel.scrollTop += above;
    else if (field.bottom > shownBottom) panel.scrollTop += Math.min(field.bottom - shownBottom, above);
  }

  return { editor, images, menu, tableButton, focusAtStart };
}
