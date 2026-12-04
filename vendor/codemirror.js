// The entry of src/worqueue/web/static/vendor/codemirror.js: the names of CodeMirror 6 the body field of the detail
// panel uses (js/bodyeditor.js, js/livepreview.js), bundled by esbuild as docs/spec.md ("技術スタック") says.
// Markdown is only `markdownLanguage`: `markdown()` would bundle the parsers of HTML, CSS and JavaScript too.

export { history, defaultKeymap, historyKeymap } from "@codemirror/commands";
export { markdownLanguage } from "@codemirror/lang-markdown";
export { Language, LanguageSupport, syntaxTree } from "@codemirror/language";
export { EditorState, StateEffect } from "@codemirror/state";
export { Decoration, EditorView, ViewPlugin, WidgetType, keymap } from "@codemirror/view";
