/**
 * Stands in for JASSUB's `lfa-ponyfill` (vite.config.js `resolve.alias`,
 * #240): that looks fonts up on Google's font service, and a screen never
 * asks anyone outside the house for anything to draw a subtitle with
 * (../ass-render.js starts the renderer with `queryFonts: false`).
 */
export async function queryRemoteFonts() {
  return [];
}
