/**
 * Analog (#308): an hour and a minute hand on a dial of twelve marks, the date
 * under it. No second hand: the face turns once a minute, like every clock on
 * the wall (core/minute.js), and a sweeping hand would be a frame loop on a Pi.
 */

import { el, setText } from '../../core/dom.js';
import { clockParts, dateLine } from './common.js';

const SVG = 'http://www.w3.org/2000/svg';

function svg(name, attrs = {}) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

/** The hands' angles, in degrees from twelve: the hour hand moves with the minutes. */
export function handAngles({ hour, minute }) {
  return { hour: ((hour % 12) + minute / 60) * 30, minute: minute * 6 };
}

export function build() {
  const dial = svg('svg', { class: 'hd-cface__dial', viewBox: '0 0 200 200', 'aria-hidden': 'true' });
  dial.append(svg('circle', { class: 'hd-cface__rim', cx: 100, cy: 100, r: 94 }));
  for (let mark = 0; mark < 12; mark += 1) {
    const major = mark % 3 === 0;
    dial.append(svg('line', {
      class: major ? 'hd-cface__mark is-major' : 'hd-cface__mark',
      x1: 100, y1: major ? 14 : 18, x2: 100, y2: 28,
      transform: `rotate(${mark * 30} 100 100)`,
    }));
  }
  const hourHand = svg('line', { class: 'hd-cface__hand is-hour', x1: 100, y1: 112, x2: 100, y2: 52 });
  const minuteHand = svg('line', { class: 'hd-cface__hand is-minute', x1: 100, y1: 116, x2: 100, y2: 26 });
  dial.append(hourHand, minuteHand, svg('circle', { class: 'hd-cface__pin', cx: 100, cy: 100, r: 5 }));
  const date = el('div', { class: 'hd-cface__date' });
  const node = el('div', { class: 'hd-cface hd-cface--analog', children: [dial, date] });
  return {
    node,
    paint(now) {
      const angles = handAngles(clockParts(now));
      hourHand.setAttribute('transform', `rotate(${angles.hour} 100 100)`);
      minuteHand.setAttribute('transform', `rotate(${angles.minute} 100 100)`);
      setText(date, dateLine(now));
    },
    turning: dial,
  };
}
