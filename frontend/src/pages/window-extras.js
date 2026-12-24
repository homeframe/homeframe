/**
 * The window's smaller on-demand parts (#307), one chunk (core/lazy.js,
 * `extras` in window-common.js): a tile's menu (window-tile-icon.js), a
 * forecast day (window-forecast-day.js) and how long a machine has left
 * (core/appliance-left.js). Each is opened by a person or shown on few boards,
 * so the start-up bundle carries none of them; one part is one fetch.
 */

export { windowCountdowns } from '../core/appliance-left.js';
export { openDay } from './window-forecast-day.js';
export { openTileMenu } from './window-tile-icon.js';
