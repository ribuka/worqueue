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
// images, menu, tableButton}: the editor (createBodyEditor), its images (createImageInput), its context menu
// (createBodyMenu), and the format bar's table button, which bodytables.js wires.
export function createBodyField({ host, bar, label, showError }) {
  const editor = createBodyEditor(host, { label });
  const tableButton = createFormatBar(bar, editor, host);
  // The images' paste is added first: the editor runs the handlers of a paste in the order they were added.
  const images = createImageInput(editor, showError);
  wireRichPaste(editor);
  const menu = createBodyMenu(editor, images, showError);
  return { editor, images, menu, tableButton };
}
