// Wires a column of the board as the target of a card's drop: the marks while a card is over it (the column's border
// and a line between its cards) and the place in the column a drop goes.

// Wires the drop on `column` once. `cardsOf(column)` returns the cards a drop is placed among, from the top; the
// line is drawn only between them. `onDropAt(draggedId, place)` runs on a drop, with the index in those cards before
// which it goes (see placeOf). `accepts()` returns whether the card dragged now may be dropped on the column (any, by
// default): when it may not, the column shows no marks and takes no drop.
export function wireColumnDrop(column, cardsOf, onDropAt, accepts = () => true) {
  column.addEventListener("dragover", (event) => {
    if (!accepts()) return;
    event.preventDefault();
    showDropLine(column, cardsOf(column), placeOf(cardsOf(column), event));
  });
  column.addEventListener("dragleave", (event) => {
    if (!column.contains(event.relatedTarget)) clearDropLine(column);
  });
  column.addEventListener("drop", (event) => {
    event.preventDefault();
    clearDropLine(column);
    onDropAt(Number(event.dataTransfer.getData("text/plain")), placeOf(cardsOf(column), event));
  });
}

// Returns the index among `cards` before which a drop at the pointer goes: the number of them whose middle is above it.
function placeOf(cards, event) {
  return cards.filter((c) => {
    const rect = c.getBoundingClientRect();
    return rect.top + rect.height / 2 < event.clientY;
  }).length;
}

// Marks the column as the drop target, with a line before the card of `cards` at `place` (or after the last one).
function showDropLine(column, cards, place) {
  clearDropLine(column);
  column.classList.add("drop-target");
  if (place < cards.length) cards[place].classList.add("drop-before");
  else if (cards.length > 0) cards[cards.length - 1].classList.add("drop-after");
}

// Removes the marks of showDropLine.
function clearDropLine(column) {
  column.classList.remove("drop-target");
  for (const c of column.querySelectorAll(".drop-before, .drop-after")) c.classList.remove("drop-before", "drop-after");
}
