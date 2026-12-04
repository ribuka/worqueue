// Folds a detail panel (the task's or the note's) away by its 畳む and shows it again by #detail-expand: hidden, with
// all it shows and all typed kept, and put back where it was scrolled.

// Wires the folding of `panel` and returns {show(), toTop(), collapse(), expand(), unfold(), close()}. `collapseButton`
// is the panel's 畳む (the focus goes back to it on expand()); `expandButton` is #detail-expand (shared by the panels:
// only one is open at a time), which can be pressed only while the panel is folded.
export function createPanelFold(panel, { collapseButton, expandButton }) {
  // Whether the panel open is folded away: until #detail-expand, or the user opening something in it, shows it again.
  // Reads and writes keep it folded.
  let collapsed = false;
  // Where the panel was scrolled when folded, put back when it is shown again (a hidden element may lose it).
  let foldedScroll = 0;

  // Keeps whether the panel is folded; #detail-expand can be pressed only while it is.
  function setCollapsed(value) {
    collapsed = value;
    expandButton.disabled = !value;
  }

  // Shows the folded panel again where it was scrolled; does nothing unless folded.
  function unfold() {
    if (!collapsed) return;
    setCollapsed(false);
    panel.hidden = false;
    panel.scrollTop = foldedScroll;
  }

  return {
    // Shows the panel (after it was filled), unless it is folded.
    show() {
      panel.hidden = collapsed;
    },
    // Puts the panel at its top, also where it is shown again at when folded.
    toTop() {
      panel.scrollTop = 0;
      foldedScroll = 0;
    },
    // Folds the panel open away (畳む): hides it and closes its popups; the focus goes to #detail-expand.
    collapse() {
      foldedScroll = panel.scrollTop;
      for (const menu of panel.querySelectorAll("details.menu[open]")) menu.open = false;
      setCollapsed(true);
      panel.hidden = true;
      expandButton.focus();
    },
    // Shows the folded panel again as it was (#detail-expand), with the focus on 畳む; does nothing unless folded.
    expand() {
      if (!collapsed) return;
      unfold();
      collapseButton.focus();
    },
    unfold,
    // Hides the panel; a folded one is no longer folded (#detail-expand can no longer show it). The button is left as
    // it is when this panel was not folded: the other panel may be.
    close() {
      if (collapsed) setCollapsed(false);
      foldedScroll = 0;
      panel.hidden = true;
    },
  };
}
