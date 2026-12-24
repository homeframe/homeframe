/**
 * The night face (#308): the time in dim warm ink on black, nothing else lit.
 * For a bedroom: no date, no accent, no fills, and the same near-black ground
 * whatever the resting palette, as the night controls' face keeps
 * (runtime/css/faces/night.css). Its own face, not the night controls: there
 * is nothing on it to press.
 */

import { el, setText } from '../../core/dom.js';
import { timeParts } from './common.js';

export function build() {
  const digits = el('span', { class: 'hd-cface__digits' });
  const period = el('span', { class: 'hd-cface__period' });
  const node = el('div', {
    class: 'hd-cface hd-cface--night',
    children: [el('div', { class: 'hd-cface__time', children: [digits, period] })],
  });
  return {
    node,
    paint(now) {
      const time = timeParts(now);
      setText(digits, time.digits);
      setText(period, time.period);
    },
    turning: digits,
  };
}
