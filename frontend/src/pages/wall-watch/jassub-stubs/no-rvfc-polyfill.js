/**
 * Stands in for JASSUB's `rvfc-polyfill` (vite.config.js `resolve.alias`,
 * #240): that polyfill is GPL-3.0, so it is not shipped. It adds
 * `requestVideoFrameCallback` where a browser lacks it; ../ass-render.js
 * starts the renderer only where the browser has its own.
 */
export {};
