/**
 * Big minimal (#308): the time alone, as big as the glass allows, and the
 * date small under it. The meridiem is set small beside the digits so the
 * digits can take the width.
 */

import { el, setText } from '../../core/dom.js';
import { dateLine, timeParts } from './common.js';

export function build() {
  const digits = el('span', { class: 'hd-cface__digits' });
  const period = el('span', { class: 'hd-cface__period' });
  const date = el('div', { class: 'hd-cface__date' });
  const node = el('div', {
    class: 'hd-cface hd-cface--big',
    children: [el('div', { class: 'hd-cface__time', children: [digits, period] }), date],
  });
  return {
    node,
    paint(now) {
      const time = timeParts(now);
      setText(digits, time.digits);
      setText(period, time.period);
      setText(date, dateLine(now));
    },
    /** The node whose text turns each minute (core/motion.js settleRepaint). */
    turning: digits,
  };
}
