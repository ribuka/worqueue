// The dialog that asks before something hard to take back: a heading, one line, the button that goes back
// (focused) and the red one that goes on.

const dialog = document.getElementById("confirm-dialog");

// Shows the dialog with `title`, `message`, and the texts of its buttons (`back` and `proceed`), and returns a Promise
// of whether to go on (true: `proceed`) or not (false: `back`, Esc, or a click outside the dialog).
// While the dialog is open (asking for something else), it is not shown again and the answer is false at once: one
// answer must not go on with two things. Only a change of the hash (such as the browser's back) asks then, as the
// dialog is modal; app.js puts the URL back.
export function confirmAction({ title, message, back, proceed }) {
  if (dialog.open) return Promise.resolve(false);
  document.getElementById("confirm-title").textContent = title;
  document.getElementById("confirm-message").textContent = message;
  document.getElementById("confirm-back").textContent = back;
  document.getElementById("confirm-proceed").textContent = proceed;
  // Esc closes the dialog without a button, keeping the value of the last one.
  dialog.returnValue = "";
  dialog.showModal();
  return new Promise((resolve) => {
    // The `close` event comes in a later task: one of the dialog closed just before it was shown again (asking again
    // at once) reaches this listener while the dialog is open, and is not its answer.
    const answer = () => {
      if (dialog.open) return;
      dialog.removeEventListener("close", answer);
      resolve(dialog.returnValue === "proceed");
    };
    dialog.addEventListener("close", answer);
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
