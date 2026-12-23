/**
 * A child's drawing on the wall's resting photos (#240, #262): shown whole
 * over its own blurred copy, with whose it is and when, as a Frame shows it.
 * Fetched with the first drawing a wall shows (runtime/backgrounds.js), not at
 * start (NFR-2, core/lazy.js).
 */

import sheetUrl from './wall-drawing.css?url';
import { el, setText } from '../core/dom.js';
import { lazySheet } from '../core/lazy.js';
import { drawingText } from '../core/photo-caption.js';

/** `image` whole (CSS .is-whole), its ground the blurred copy at `blur`; settles when the sheet applies. */
export async function dress(image, blur) {
  await lazySheet(sheetUrl);
  image.classList.add('is-whole');
  // setProperty: the one path every engine runs through the same way
  image.style.setProperty('background-image', `url("${blur}")`);
}

/** The drawing's line, `{ by, month }`, along the bottom of the album's `holder`; none clears it. */
export function say(holder, drawing) {
  let caption = holder.querySelector('.hd-album__caption');
  if (!caption) holder.append(caption = el('div', { class: 'hd-album__caption' }));
  setText(caption, drawing ? drawingText(drawing) : '');
}
