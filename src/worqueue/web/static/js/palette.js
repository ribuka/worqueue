// The colors a task's body may give its text and the background of its text (palette.json, which the server reads
// too in web/palette.py). It is imported as a JSON module, not fetched by a top-level await: a module that awaits
// makes the page's modules run after its load event, and a test that acts once the page is loaded then raced the
// app's start.

import palette from "../palette.json" with { type: "json" };

// The number of colors in a row of each palette: one per hue (its shades are the rows).
export const COLUMNS = palette.columns;
// Each palette: [{name, light, dark}], row by row; the body holds a color as its light value.
export const TEXT_COLORS = palette.text;
export const BACKGROUND_COLORS = palette.background;
