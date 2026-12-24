/**
 * What every clock face shares (#308): the house's hour and minute, its date
 * line and its time split into digits and a meridiem.
 *
 * On the house's clock, not the device's: a screen on another zone (a Pi never
 * set up, a tablet carried abroad) still says the house's time, as the house's
 * events do (core/format.js `houseTimeZone`). 12 or 24 hours is the house's
 * setting, else the language's (`clockIsTwelveHour`).
 */

import { el } from '../../core/dom.js';
import { clockIsTwelveHour, houseTimeZone } from '../../core/format.js';
import { formatLocale } from '../../core/i18n.js';

const formatters = new Map();

/** One Intl formatter per locale, zone and options: built once, not every minute. */
function formatter(locale, options) {
  const zone = houseTimeZone();
  const key = `${locale}|${zone}|${JSON.stringify(options)}`;
  let made = formatters.get(key);
  if (!made) {
    made = new Intl.DateTimeFormat(locale, zone ? { ...options, timeZone: zone } : options);
    formatters.set(key, made);
  }
  return made;
}

/** `{ hour: 0-23, minute: 0-59 }` on the house's clock. */
export function clockParts(now) {
  const parts = formatter('en-US', { hour: 'numeric', minute: 'numeric', hourCycle: 'h23' }).formatToParts(now);
  const read = (type) => Number(parts.find((part) => part.type === type)?.value ?? 0);
  return { hour: read('hour') % 24, minute: read('minute') };
}

/**
 * The time as this house writes it, in pieces: `digits` ("4:05", "16:05"),
 * and `period` ("PM"), empty on a 24-hour clock. A face sets the meridiem
 * smaller than the digits, so the digits can be as big as the glass allows.
 */
export function timeParts(now) {
  const twelve = clockIsTwelveHour();
  const parts = formatter(formatLocale(), { hour: 'numeric', minute: '2-digit', hour12: twelve }).formatToParts(now);
  const period = parts.filter((part) => part.type === 'dayPeriod').map((part) => part.value).join('');
  const digits = parts
    .filter((part) => part.type !== 'dayPeriod')
    .map((part) => part.value)
    .join('')
    .trim();
  return { digits, period };
}

/** "Thursday, December 24", in the screen's language, on the house's calendar. */
export function dateLine(now) {
  return formatter(formatLocale(), { weekday: 'long', month: 'long', day: 'numeric' }).format(now);
}

/** Whether the screen speaks English: the word clock's words are US English. */
export function speaksEnglish() {
  return /^en\b/i.test(formatLocale() || 'en');
}

/** The time's row: `first` (the digits, or the flip cards) and the meridiem after it. */
export function timeRow(first) {
  const period = el('span', { class: 'hd-cface__period' });
  return { period, row: el('div', { class: 'hd-cface__time', children: [first, period] }) };
}

/** The digits of a time, set big. */
export const digitsNode = () => el('span', { class: 'hd-cface__digits' });

/** The line under a face: its date, or the word clock's part of the day. */
export const dateNode = () => el('div', { class: 'hd-cface__date' });
