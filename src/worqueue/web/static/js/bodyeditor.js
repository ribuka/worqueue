// The body field of the detail panel's edit form: a CodeMirror 6 editor that holds the body's Markdown as text (it
// never rewrites what is not edited) and shows it with the live preview (livepreview.js) on the lines without the
// cursor.

import {
  EditorState,
  EditorView,
  Language,
  LanguageSupport,
  StateEffect,
  defaultKeymap,
  history,
  historyKeymap,
  keymap,
  markdownLanguage,
} from "../vendor/codemirror.js";
import { livePreview } from "./livepreview.js";

// Markdown as the server reads it (web/markdown.py, without raw HTML): CommonMark and GFM without HTML blocks, so that
// a line of a format's tag alone (`<u>`) is in its paragraph, as the server pairs it, not a block of HTML.
const bodyLanguage = new Language(
  markdownLanguage.data,
  markdownLanguage.parser.configure({ remove: ["HTMLBlock"] }),
  [],
  "markdown",
);

// Makes the editor of the body in `host` (an empty element), named by the element of ID `label`, and returns it:
// - value: its text; setValue(text) puts another text, forgetting what undo would take back, with no `input` event
//   (the form is being filled, which changes nothing unsaved);
// - selection: {from, to}, counted in characters as a textarea's selectionStart and selectionEnd;
// - replace(from, to, text, selection): replaces those characters by `text` in one edit that undo takes back alone
//   (not joined with the typing before it), then selects `selection` ({from, to}), by default puts the cursor after
//   `text`;
// - focus(); view: its EditorView; addExtension(extension): adds a CodeMirror extension (e.g. handlers of DOM
//   events, the format bar's keys), kept by setValue, before the editor's own (its keys win over the default keys).
// Each edit that changes the text sends an `input` event from `host` (the form draws its unsaved changes). Tab is not
// taken: it moves to the next field, as from a textarea.
export function createBodyEditor(host, { label }) {
  const added = [];
  const sendInput = EditorView.updateListener.of((update) => {
    if (update.docChanged) host.dispatchEvent(new Event("input", { bubbles: true }));
  });
  const extensions = () => [
    ...added,
    history(),
    keymap.of([...defaultKeymap, ...historyKeymap]),
    new LanguageSupport(bodyLanguage),
    EditorView.lineWrapping,
    EditorView.contentAttributes.of({ "aria-labelledby": label, "aria-multiline": "true" }),
    livePreview,
    sendInput,
  ];
  const view = new EditorView({ parent: host, state: EditorState.create({ extensions: extensions() }) });

  return {
    view,
    get value() {
      return view.state.doc.toString();
    },
    setValue(text) {
      view.setState(EditorState.create({ doc: text, extensions: extensions() }));
    },
    get selection() {
      const { from, to } = view.state.selection.main;
      return { from, to };
    },
    replace(from, to, text, selection = { from: from + text.length, to: from + text.length }) {
      view.dispatch({
        changes: { from, to, insert: text },
        selection: { anchor: selection.from, head: selection.to },
        scrollIntoView: true,
        // Not `input.type`: the history joins only typing and deleting with the edit before.
        userEvent: "input.replace",
      });
    },
    focus() {
      view.focus();
    },
    addExtension(extension) {
      added.push(extension);
      // The state's fields (the text, the selection, the history) are kept: the new configuration still has them.
      view.dispatch({ effects: StateEffect.reconfigure.of(extensions()) });
    },
  };
}
