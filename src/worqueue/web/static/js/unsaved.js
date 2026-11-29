// Asks before what is typed and not saved is discarded: the dialog that names the unsaved fields (編集に戻る or
// discard), and the browser's own confirmation when the page is left.

const dialog = document.getElementById("unsaved-dialog");

// Shows the dialog naming `fields` (their names on the screen) and returns a Promise of whether to discard them
// (true) or go back to editing (false: 編集に戻る, Esc, or a click outside the dialog). `cancel` is true for
// キャンセル, which goes nowhere: its discard button reads 破棄する instead of 破棄して移る.
export function confirmDiscard(fields, { cancel = false } = {}) {
  document.getElementById("unsaved-fields").textContent = fields.join("・");
  document.getElementById("unsaved-discard").textContent = cancel ? "破棄する" : "破棄して移る";
  // Esc closes the dialog without a button, keeping the value of the last one.
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "discard"), { once: true });
  });
}

// A click on the backdrop targets the dialog itself, outside its box.
dialog.addEventListener("click", (event) => {
  if (event.target !== dialog) return;
  const box = dialog.getBoundingClientRect();
  const inside =
    event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
  if (!inside) dialog.close();
});

// Has the browser ask before the page is reloaded, closed, or left while `hasUnsaved()` is true.
export function confirmBeforeUnload(hasUnsaved) {
  window.addEventListener("beforeunload", (event) => {
    if (hasUnsaved()) event.preventDefault();
  });
}
