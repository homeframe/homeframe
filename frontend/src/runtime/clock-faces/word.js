/**
 * The word clock (#308): "It's twenty-five past ten, in the evening", to the
 * nearest five minutes, as a word clock reads. US English: its words are the
 * clock itself rather than a label around it, so they are not translated, and
 * a screen in another language wears big minimal instead (screensaver.js).
 */

import { el, setText } from '../../core/dom.js';
import { clockParts } from './common.js';

const HOURS = ['twelve', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven'];
const MINUTES = { 5: 'five', 10: 'ten', 15: 'quarter', 20: 'twenty', 25: 'twenty-five', 30: 'half' };

/**
 * The time in words: `{ lead, words, period }` — "It's", "quarter to
 * eleven", "in the morning". Noon and midnight say themselves, without a period.
 */
export function timeInWords({ hour, minute }) {
  let rounded = Math.round(minute / 5) * 5;
  let h = hour;
  if (rounded === 60) {
    rounded = 0;
    h = (h + 1) % 24;
  }
  // "to" names the coming hour.
  const named = rounded > 30 ? (h + 1) % 24 : h;
  const name = HOURS[named % 12];
  let words;
  if (rounded === 0) {
    if (named === 0) return { lead: 'It’s', words: 'midnight', period: '' };
    if (named === 12) return { lead: 'It’s', words: 'noon', period: '' };
    words = `${name} o’clock`;
  } else if (rounded <= 30) {
    words = `${MINUTES[rounded]} past ${name}`;
  } else {
    words = `${MINUTES[60 - rounded]} to ${name}`;
  }
  return { lead: 'It’s', words, period: periodOf(named, rounded) };
}

/** Morning until noon, afternoon until five, evening until nine, then night. */
function periodOf(hour, minute) {
  // "quarter to twelve" at 11:45 is still the morning; noon itself has no period.
  const at = (hour + (minute > 30 ? -1 : 0) + 24) % 24;
  if (at >= 5 && at < 12) return 'in the morning';
  if (at >= 12 && at < 17) return 'in the afternoon';
  if (at >= 17 && at < 21) return 'in the evening';
  return 'at night';
}

export function build() {
  const lead = el('div', { class: 'hd-cface__lead' });
  const words = el('div', { class: 'hd-cface__words' });
  const period = el('div', { class: 'hd-cface__date' });
  const node = el('div', { class: 'hd-cface hd-cface--word', children: [lead, words, period] });
  return {
    node,
    paint(now) {
      const said = timeInWords(clockParts(now));
      setText(lead, said.lead);
      setText(words, said.words);
      setText(period, said.period);
    },
    turning: words,
  };
}
