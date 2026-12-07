// Folds a detail panel (the task's or the note's) away by its 畳む, or by a click outside it, and shows it again by
// #detail-expand: hidden, with all it shows and all typed kept, and put back where it was scrolled. #detail-expand
// tells when the panel folded away holds something unsaved.

// The name of #detail-expand, and the one it has while the panel folded away holds something unsaved.
const EXPAND_NAME = "詳細パネルを開く";
const EXPAND_UNSAVED_NAME = "詳細パネルを開く（未保存の変更があります）";

// Wires the folding of `panel` and returns {show(), toTop(), collapse(), expand(), unfold(), close(),
// collapseOnClickOutside(options)}. `collapseButton` is the panel's 畳む (the focus goes back to it on expand());
// `expandButton` is #detail-expand (shared by the panels: only one is open at a time), which can be pressed only while
// the panel is folded, and is marked (`data-unsaved`, and its name) while the panel folded holds something unsaved, as
// `unsaved()` tells when it is folded.
export function createPanelFold(panel, { collapseButton, expandButton, unsaved = () => false }) {
  // Whether the panel open is folded away: until #detail-expand, or the user opening something in it, shows it again.
  // Reads and writes keep it folded.
  let collapsed = false;
  // Where the panel was scrolled when folded, put back when it is shown again (a hidden element may lose it).
  let foldedScroll = 0;

  // Marks #detail-expand while the panel is folded and what it shows again holds something unsaved.
  function markUnsaved() {
    const marked = collapsed && unsaved();
    expandButton.toggleAttribute("data-unsaved", marked);
    const name = marked ? EXPAND_UNSAVED_NAME : EXPAND_NAME;
    expandButton.setAttribute("aria-label", name);
    expandButton.title = name;
  }

  // Keeps whether the panel is folded; #detail-expand can be pressed only while it is (see markUnsaved).
  function setCollapsed(value) {
    collapsed = value;
    expandButton.disabled = !value;
    markUnsaved();
  }

  // Shows the folded panel again where it was scrolled; does nothing unless folded.
  function unfold() {
    if (!collapsed) return;
    setCollapsed(false);
    panel.hidden = false;
    panel.scrollTop = foldedScroll;
  }

  // Folds the panel open away: hides it and closes its popups.
  function foldAway() {
    foldedScroll = panel.scrollTop;
    for (const menu of panel.querySelectorAll("details.menu[open]")) menu.open = false;
    setCollapsed(true);
    panel.hidden = true;
  }

  return {
    // Shows the panel (after it was filled), unless it is folded; a folded one filled again (after a save, say) marks
    // #detail-expand again by what it holds now.
    show() {
      panel.hidden = collapsed;
      if (collapsed) markUnsaved();
    },
    // Puts the panel at its top, also where it is shown again at when folded.
    toTop() {
      panel.scrollTop = 0;
      foldedScroll = 0;
    },
    // Folds the panel open away (畳む); the focus goes to #detail-expand.
    collapse() {
      foldAway();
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
    // Folds the panel shown away when the user clicks (with the pointer) outside it: pressed and released outside the
    // panel and the elements `keeps(element)` is true of (a dialog over the page, a menu of the panel put elsewhere),
    // unless the click asked the panel for something (`requests()`, a count of the asks, changed by then: opening
    // another task, a draft, or closing it). The focus moves to #detail-expand only when it was in the panel.
    collapseOnClickOutside({ keeps, requests }) {
      let pressed = null;
      const outside = (target) => target instanceof Element && !panel.contains(target) && !keeps(target);
      document.addEventListener(
        "pointerdown",
        (event) => {
          pressed = event.target;
        },
        true,
      );
      document.addEventListener(
        "click",
        (event) => {
          const from = pressed;
          pressed = null;
          if (panel.hidden || event.detail === 0 || event.button !== 0) return;
          if (!outside(event.target) || !outside(from)) return;
          const before = requests();
          // The click's own handlers (and the promises they start, before asking anything) run first.
          setTimeout(() => {
            if (panel.hidden || requests() !== before) return;
            const focused = panel.contains(document.activeElement);
            foldAway();
            if (focused) expandButton.focus();
          });
        },
        true,
      );
    },
  };
}
