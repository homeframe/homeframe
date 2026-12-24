/**
 * Big minimal (#308): the time alone, as big as the glass allows, and the
 * date small under it. The meridiem is set small beside the digits so the
 * digits can take the width.
 */

import { el, setText } from '../../core/dom.js';
import { dateLine, dateNode, digitsNode, timeParts, timeRow } from './common.js';

export function build() {
  const digits = digitsNode();
  const { row, period } = timeRow(digits);
  const date = dateNode();
  return {
    node: el('div', { class: 'hd-cface hd-cface--big', children: [row, date] }),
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
