// Select all within an element: makes Ctrl+A (⌘+A on a Mac) select only the content of an element shown to read (the
// body of a task or a note), once the element or something in it has the focus, instead of the whole page.

// Whether a keydown is Ctrl+A or ⌘+A, without Alt or Shift.
function isSelectAll(event) {
  return (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "a";
}

// Lets `element` take the focus by a click (not by Tab), and makes Ctrl+A (⌘+A) pressed while it or something in it
// has the focus select only its content.
export function selectAllWithin(element) {
  element.tabIndex = -1;
  element.addEventListener("keydown", (event) => {
    if (!isSelectAll(event)) return;
    event.preventDefault();
    window.getSelection().selectAllChildren(element);
  });
}
