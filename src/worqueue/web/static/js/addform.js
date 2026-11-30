// Sends the form that adds a task to the end of the queue.

// Wires the add form; `add(fields, onAdded)` creates the task, refreshes the page, and opens the task in the detail
// panel (given by app.js: detail.js's). Once it is created, the title and the due date are cleared; the kind and the
// assignee stay for the next one.
export function setUpAddForm(add) {
  const form = document.getElementById("add-form");
  const title = document.getElementById("add-title");
  const due = document.getElementById("add-due");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const fields = {
      title: title.value,
      kind: document.getElementById("add-kind").value,
      assignee: document.getElementById("add-assignee").value,
      due: due.value || null,
    };
    add(fields, () => {
      title.value = "";
      due.value = "";
    });
  });
}
