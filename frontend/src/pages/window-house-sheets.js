/**
 * The house menu's weather and people sheets (window-menu.js), and the day
 * names the calendar and a forecast day share with them: code loaded on demand
 * (`houseSheetsPart`, #321), opened by a person from the menu and fetched ahead
 * in idle time (core/lazy.js), so the open is the same synchronous build it was.
 */

import { el } from '../core/dom.js';
import { formatTime, isolate } from '../core/format.js';
import { conditionLabel, weatherIcon } from '../core/weather.js';
import { alertDetails, alertsOf, healthLevelsOf, levelsDetails } from '../core/weather-alerts.js';
import { faceCircle, hasNumber, row, rowLevel, rowName, rowOpen, rows, section } from './window-parts.js';
import { formatLocale, t } from '../core/i18n.js';
import { ondemandWords } from '../core/ondemand-words.js';
import { gameLine } from '../core/games.js';
import { airText } from './window-air.js';
import { DAY_MS, midnight } from './window-house.js';

/** The words of the air quality screen (i18n/<tag>/ondemand.json), in this screen's language. */
export function ready() {
  return ondemandWords();
}

/** "Today", "Tomorrow", "Friday 30 Oct". */
export function dayName(day, now = new Date()) {
  const diff = Math.round((midnight(day) - midnight(now)) / DAY_MS);
  if (diff === 0) return t('window.day.todayWord');
  if (diff === 1) return t('window.day.tomorrowWord');
  return day.toLocaleDateString(formatLocale(), { weekday: 'long', day: 'numeric', month: 'short' });
}

/** "Today", "Tomorrow", "Friday": a forecast day, no date. */
export function weekday(day, now = new Date()) {
  const diff = Math.round((midnight(day) - midnight(now)) / DAY_MS);
  return diff === 0 || diff === 1 ? dayName(day, now) : day.toLocaleDateString(formatLocale(), { weekday: 'long' });
}

/** The forecast's days from today on: just after midnight a forecast can still
 *  lead with the day that has ended ("Monday" above "Today", 2026-11-03). */
export function daysFromToday(daily, now = new Date()) {
  return (daily ?? []).filter((d) => midnight(new Date(d.datetime)) >= midnight(now));
}

/** The weather sheet: now, today in a line, then a row a day. `openDay(day)`,
 *  when given, makes each day a row that opens its hours, rain and wind. */
/** The weather's head (big icon, temperature, words) and the row's small
 *  icon: the weather sheet's, and a forecast day's (window-forecast-day.js). */
export function wxHead(extra = []) {
  const icon = el('span', { class: 'hd-win__wx-icon' });
  const temp = el('span', { class: 'hd-win__wx-temp' });
  const said = el('span', { class: 'hd-win__wx-said' });
  const node = el('div', {
    class: 'hd-win__wx-now',
    children: [icon, el('div', { class: 'hd-win__wx-words', children: [el('div', { children: [temp, said] }), ...extra] })],
  });
  return { node, icon, temp, said };
}
export const wxSmall = (condition) => el('span', { class: 'hd-win__wx-small', children: [weatherIcon(condition, { size: 32 })] });

export function weatherSheet(weatherId, forecast, dayLine, openDay = null) {
  const today = el('span', { class: 'hd-win__wx-today' });
  const { node: now, icon, temp, said } = wxHead([today]);
  const list = rows([]);
  const days = section({ title: 'Next days', children: [list] });
  // Official alerts in full (core/weather-alerts.js): the sheet scrolls.
  const official = section({ title: t('weather.alert.title'), icon: 'alert', children: [] });
  official.hidden = true;
  // DWD's UV index and heat stress (#240), after the next days.
  const levelsPart = section({ title: t('weather.levels.title'), icon: 'temperature', children: [] });
  levelsPart.hidden = true;
  let last = '';
  const paint = (states) => {
    const s = states?.[weatherId];
    const { daily, hourly } = forecast();
    const alerts = alertsOf(s);
    const levels = healthLevelsOf(s);
    const key = JSON.stringify([s?.state, s?.attributes?.temperature, daily.length, daily[0]?.datetime, dayLine(daily, hourly), alerts, levels]);
    if (key === last) return;
    last = key;
    official.hidden = !alerts.length;
    official.replaceChildren(official.firstChild, alertDetails(alerts));
    levelsPart.hidden = !levels;
    levelsPart.replaceChildren(levelsPart.firstChild, ...(levels ? [levelsDetails(levels)] : []));
    days.hidden = !daily.length;
    const known = s && s.state !== 'unavailable' && s.state !== 'unknown';
    icon.replaceChildren(...(known ? [weatherIcon(s.state, { size: 96 })] : []));
    temp.textContent = known && s.attributes?.temperature !== undefined ? `${Math.round(s.attributes.temperature)}°` : '—';
    said.textContent = known ? conditionLabel(s.state) : 'No weather';
    today.textContent = dayLine(daily, hourly);
    list.replaceChildren(...daysFromToday(daily).slice(0, 7).map((d) => {
      const at = new Date(d.datetime);
      const rain = d.precipitation_probability;
      const level = rowLevel();
      level.textContent = [
        rain ? `${Math.round(rain)}% rain` : null,
        hasNumber(d.temperature) ? `${Math.round(d.temperature)}°${hasNumber(d.templow) ? ` / ${Math.round(d.templow)}°` : ''}` : null,
      ].filter(Boolean).join(' · ');
      const parts = [
        el('span', { class: 'hd-win__agenda-time', text: weekday(at) }),
        wxSmall(d.condition),
        rowName(conditionLabel(d.condition)),
        level,
      ];
      return row(openDay ? [rowOpen(parts, () => openDay(d))] : parts, ['hd-win__row--solo']);
    }));
  };
  return { title: 'Weather', icon: 'weather', wide: true, sections: [now, official, days, levelsPart], paint };
}

/** The air quality screen (backend air/levels.py `screen_readings`, api/air.py
 *  `GET /api/air/readings`): outdoor air, pollen, UV and indoor air, each with
 *  its value and what it means, or that the reading is missing right now. */
export function airSheet(data) {
  const noticeOf = (kind) => (Array.isArray(data?.notices) ? data.notices.find((n) => n?.kind === kind) : null);
  const said = (kind, reading, words) => {
    if (!reading) return t('air.screen.missing');
    const notice = noticeOf(kind);
    const line = notice ? airText(notice) : '';
    return line || words(reading);
  };
  const aqiWords = (reading) => t('air.screen.aqi', {
    band: t(`air.screen.aqiBand.${reading.band ?? 'good'}`), aqi: Number(reading.aqi) || 0,
  });
  const rowsOf = [
    ['outdoor', t('air.screen.outdoor'), data?.outdoor, aqiWords],
    ['pollen', t('air.screen.pollen'), data?.pollen,
      (reading) => t(`air.screen.pollenBand.${reading.band ?? 'none'}`)],
    ['uv', t('air.screen.uv'), data?.uv,
      (reading) => t('air.screen.uvValue', { band: t(`air.screen.uvBand.${reading.band ?? 'low'}`), uv: Number(reading.value) || 0 })],
    ['indoor', t('air.screen.indoor'), data?.indoor,
      (reading) => (reading.room
        ? t('air.screen.aqiRoom', { band: t(`air.screen.aqiBand.${reading.band ?? 'good'}`), aqi: Number(reading.aqi) || 0, room: isolate(reading.room) })
        : aqiWords(reading))],
  ];
  const list = rows(rowsOf.map(([kind, label, reading, words]) => {
    const level = rowLevel();
    level.textContent = said(kind, reading, words);
    return row([rowName(label), level], ['hd-win__row--solo']);
  }));
  return { title: t('window.menu.air'), icon: 'leaf', wide: true, sections: [list], paint: () => {} };
}

/** "Home since 3:12 PM", "Away", "At Work since 9:02 AM". */
export function whereLine(state, now = new Date()) {
  if (!state || state.state === 'unknown' || state.state === 'unavailable') return 'Not known';
  const since = state.last_changed ? new Date(state.last_changed) : null;
  const when = since && !Number.isNaN(since.getTime())
    ? (now - since < DAY_MS && since.getDate() === now.getDate()
      ? ` since ${formatTime(since)}`
      : ` since ${since.toLocaleDateString(formatLocale(), { weekday: 'short' })}`)
    : '';
  if (state.state === 'home') return `Home${when}`;
  if (state.state === 'not_home') return `Away${when}`;
  return `At ${isolate(state.state)}${when}`;  // a zone's name
}

/** "Home since 8:05 AM · phone 80%": where, and the phone's battery when there is one. */
export function personLine(state, battery, now = new Date()) {
  const where = whereLine(state, now);
  const pct = Number(battery?.state);
  return battery && battery.state !== '' && Number.isFinite(pct) ? `${where} · phone ${Math.round(pct)}%` : where;
}

/** Everyone, a row each: their face, their name, where and since when, their phone's battery. */
export function peopleSection(people, nameOf, faceOf, phoneOf = () => null) {
  const lines = people.map((id) => {
    const face = faceCircle();
    const where = rowLevel();
    const name = rowName();
    return { id, face, where, name, node: row([face, name, where], ['hd-win__row--solo', 'hd-win__row--person']) };
  });
  // Rows straight under the sheet's own "People": a "Family" heading over them said it twice.
  const node = rows(lines.map((l) => l.node));
  const paint = (states) => lines.forEach((l) => {
    const s = states?.[l.id];
    l.name.textContent = nameOf(l.id, s);
    const phone = phoneOf(l.id);
    l.where.textContent = personLine(s, phone ? states?.[phone] : null);
    l.node.classList.toggle('is-home', s?.state === 'home');
    const img = faceOf(l.id, s);
    if (l.face.firstChild !== img) l.face.replaceChildren(img);
  });
  return { node, paint };
}

/** Playing now (#342, core/games.js): a row a console being played, "Robin
 *  is playing Astro Bot on the PS5" and since when; nothing at all while
 *  nothing plays (or the screen may not be told). Repaints itself when a
 *  game starts or stops; `destroy` stops that. */
export function playingSection(read, listen) {
  const list = rows([]);
  const node = section({ title: t('playing.title'), icon: 'gamepad', children: [list] });
  const paint = () => {
    const playing = read() ?? [];
    node.hidden = playing.length === 0;
    list.replaceChildren(...playing.map((r) => {
      const since = r.since ? new Date(r.since) : null;
      const when = rowLevel();
      when.textContent = since && !Number.isNaN(since.getTime()) ? t('playing.since', { time: formatTime(since) }) : '';
      return row([rowName(gameLine(r)), when], ['hd-win__row--solo']);
    }));
  };
  const stop = listen(paint);
  paint();
  return { node, paint, destroy: stop };
}
