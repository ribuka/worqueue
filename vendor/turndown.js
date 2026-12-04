// The entry of src/worqueue/web/static/vendor/turndown.js: turndown and the table rules of its GFM plugin, which the
// paste with formats into the body field uses (js/richpaste.js), bundled by esbuild as docs/spec.md ("技術スタック")
// says. The plugin's other rules are not taken: richpaste.js writes the formats (strikethrough among them) itself.

export { default as TurndownService } from "turndown";
export { tables } from "@joplin/turndown-plugin-gfm";
