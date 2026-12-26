/**
 * One forecast day, opened from the weather sheet's "Next days" (#307): the
 * day's high and low, its rain and wind, then its hours, as far as Home
 * Assistant's hourly forecast reaches (most say the next two days).
 *
 * Code loaded on demand (core/lazy.js, window-extras.js):
 * opened by a person, from a sheet most screens seldom open.
 */

import { el } from '../core/dom.js';
import { formatTime } from '../core/format.js';
import { t } from '../core/i18n.js';
import '../core/ondemand-words.js';
import { conditionLabel, weatherIcon } from '../core/weather.js';
import { midnight } from './window-house.js';
import { dayName, wxHead, wxSmall } from './window-house-sheets.js';
import { hasNumber, row, rowLevel, rowName, rows, section, sheetNote } from './window-parts.js';

const COMPASS = ['n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw'];

/** Where the wind comes from, in the screen's words: "NW". Null without a bearing. */
export function windFrom(bearing) {
  const deg = Number(bearing);
  if (bearing === null || bearing === undefined || bearing === '' || !Number.isFinite(deg)) return null;
  return t(`weather.wind.${COMPASS[Math.round((((deg % 360) + 360) % 360) / 45) % 8]}`);
}

/** "14 km/h NW", "14 km/h", or null when the forecast says nothing of the wind. */
export function windText(item, unit = '') {
  if (!hasNumber(item?.wind_speed)) return null;
  const speed = `${Math.round(item.wind_speed)}${unit ? ` ${unit}` : ''}`;
  const from = windFrom(item.wind_bearing);
  return from ? t('weather.day.windFrom', { speed, from }) : speed;
}

/** "60%, 4 mm", "60%", "4 mm", or null. */
export function rainText(item, unit = '') {
  const chance = hasNumber(item?.precipitation_probability) ? `${Math.round(item.precipitation_probability)}%` : null;
  const amount = hasNumber(item?.precipitation) && item.precipitation > 0
    ? `${Math.round(item.precipitation * 10) / 10}${unit ? ` ${unit}` : ''}` : null;
  return [chance, amount].filter(Boolean).join(', ') || null;
}

/** The hours of `day` in the hourly forecast, from the hour now on when it is today. */
export function hoursOf(day, hourly = [], now = new Date()) {
  const start = midnight(day).getTime();
  const end = start + 86400_000;
  const from = Math.max(start, now.getTime() - 3600_000);
  return (hourly ?? []).filter((hour) => {
    const at = Date.parse(hour?.datetime ?? '');
    return Number.isFinite(at) && at >= from && at < end;
  });
}

/**
 * The day's sheet. `day` is one entry of the daily forecast; `forecast()` says
 * the forecast now (`{ hourly }`); `units` are the weather entity's own.
 */
export function forecastDaySheet(day, forecast, units = {}, now = new Date()) {
  const at = new Date(day.datetime);
  const known = (value) => (hasNumber(value) ? `${Math.round(value)}°` : null);
  const high = known(day.temperature);
  const low = known(day.templow);
  const { node: head, icon, temp, said } = wxHead();
  icon.append(weatherIcon(day.condition, { size: 96 }));
  temp.textContent = [high, low].filter(Boolean).join(' / ') || '—';
  said.textContent = conditionLabel(day.condition);
  const facts = [
    [t('weather.day.rain'), rainText(day, units.precipitation)],
    [t('weather.day.wind'), windText(day, units.wind)],
  ].filter(([, said]) => said).map(([name, said]) => {
    const level = rowLevel();
    level.textContent = said;
    return row([rowName(name), level], ['hd-win__row--solo']);
  });
  const list = rows([]);
  const hoursPart = section({ title: t('weather.day.hours'), icon: 'clockOutline', children: [list] });
  const paint = () => {
    const hours = hoursOf(at, forecast()?.hourly ?? [], now);
    list.replaceChildren(...(hours.length ? hours.map((hour) => {
      const level = rowLevel();
      level.textContent = [
        rainText(hour, units.precipitation),
        windText(hour, units.wind),
        known(hour.temperature),
      ].filter(Boolean).join(' · ');
      return row([
        el('span', { class: 'hd-win__agenda-time', text: formatTime(new Date(hour.datetime)) }),
        wxSmall(hour.condition),
        rowName(conditionLabel(hour.condition)),
        level,
      ], ['hd-win__row--solo']);
    }) : [sheetNote(t('weather.day.noHours'))]));
  };
  paint();
  return {
    title: dayName(at, now),
    icon: 'weather',
    wide: true,
    sections: [head, ...(facts.length ? [rows(facts)] : []), hoursPart],
    paint,
  };
}

/** Opens the day's sheet on the window (pages/window-menu.js); Back is the weather's. */
export function openDay(w, day, forecast, weatherId, back) {
  const attrs = w.live.states?.[weatherId]?.attributes ?? {};
  const units = { wind: attrs.wind_speed_unit ?? '', precipitation: attrs.precipitation_unit ?? '' };
  w.openBuilt(forecastDaySheet(day, forecast, units), { back, route: 'weather-day' });
}
