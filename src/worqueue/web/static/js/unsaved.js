// Asks before what is typed and not saved is discarded: the dialog that names the unsaved fields (編集に戻る or
// discard), and the browser's own confirmation when the page is left.

import { confirmAction } from "./confirm.js";

// Shows the dialog naming `fields` (their names on the screen) and returns a Promise of whether to discard them
// (true) or go back to editing (false: 編集に戻る, Esc, or a click outside the dialog). `cancel` is true for
// キャンセル, which goes nowhere: its discard button reads 破棄する instead of 破棄して移る.
export function confirmDiscard(fields, { cancel = false } = {}) {
  return confirmAction({
    title: "保存していない変更があります",
    message: fields.join("・"),
    back: "編集に戻る",
    proceed: cancel ? "破棄する" : "破棄して移る",
  });
}

// Has the browser ask before the page is reloaded, closed, or left while `hasUnsaved()` is true.
export function confirmBeforeUnload(hasUnsaved) {
  window.addEventListener("beforeunload", (event) => {
    if (hasUnsaved()) event.preventDefault();
  });
}
