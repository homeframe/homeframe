// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest';

import { forecastDaySheet, hoursOf, rainText, windFrom, windText } from './window-forecast-day.js';
import { weatherSheet } from './window-house-sheets.js';

/* Tap a day in the forecast for its hours, rain and wind (#307). */

const now = new Date('2026-12-22T09:30:00');
const day = (offset, hour = 12) => new Date(2026, 11, 22 + offset, hour, 0, 0).toISOString();
const DAILY = [
  { datetime: day(0), condition: 'rainy', temperature: 14, templow: 6, precipitation_probability: 60, precipitation: 4.2, wind_speed: 18, wind_bearing: 315 },
  { datetime: day(1), condition: 'sunny', temperature: 15, templow: 5, precipitation_probability: 10, wind_speed: 9 },
  { datetime: day(4), condition: 'cloudy', temperature: 12, templow: 4 },
];
const HOURLY = [8, 10, 11, 23, 24 + 9].map((h) => ({
  datetime: new Date(2026, 11, 22, h, 0, 0).toISOString(), condition: 'rainy', temperature: 10, precipitation_probability: 40, wind_speed: 12, wind_bearing: 90,
}));

describe('a day’s words', () => {
  it('says the wind and where it comes from, and the rain', () => {
    expect(windFrom(315)).toBe('NW');
    expect(windFrom(359)).toBe('N');
    expect(windFrom(null)).toBeNull();
    expect(windText(DAILY[0], 'km/h')).toBe('18 km/h NW');
    expect(windText({ wind_speed: 9 }, 'mph')).toBe('9 mph');
    expect(windText({})).toBeNull();
    expect(rainText(DAILY[0], 'mm')).toBe('60%, 4.2 mm');
    expect(rainText({ precipitation_probability: 0, precipitation: 0 })).toBe('0%');
    expect(rainText({})).toBeNull();
  });

  it('takes the day’s hours from the hour now on', () => {
    expect(hoursOf(new Date(DAILY[0].datetime), HOURLY, now).map((h) => new Date(h.datetime).getHours())).toEqual([10, 11, 23]);
    expect(hoursOf(new Date(DAILY[1].datetime), HOURLY, now)).toHaveLength(1);
  });
});

describe('the day’s sheet', () => {
  it('has the high and low, rain, wind and the hours', () => {
    const sheet = forecastDaySheet(DAILY[0], () => ({ hourly: HOURLY }), { wind: 'km/h', precipitation: 'mm' }, now);
    expect(sheet.title).toBe('Today');
    const text = sheet.sections.map((s) => s.textContent).join(' | ');
    expect(text).toContain('14° / 6°');
    expect(text).toContain('Rain60%, 4.2 mm');
    expect(text).toContain('Wind18 km/h NW');
    expect(text).toContain('Hour by hour');
    expect(sheet.sections.at(-1).querySelectorAll('.hd-win__row')).toHaveLength(3);
  });

  it('says so when the hours do not reach the day', () => {
    const sheet = forecastDaySheet(DAILY[2], () => ({ hourly: HOURLY }), {}, now);
    expect(sheet.sections.at(-1).textContent).toContain('does not reach this day');
    // No rain or wind said: no rows for them.
    expect(sheet.sections.map((s) => s.textContent).join(' ')).not.toContain('Wind');
  });

  it('opens from a day of the weather sheet', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(now);
    const openDay = vi.fn();
    const sheet = weatherSheet('weather.home', () => ({ daily: DAILY, hourly: HOURLY }), () => '', openDay);
    sheet.paint({ 'weather.home': { state: 'rainy', attributes: { temperature: 11 } } });
    const rows = sheet.sections.flatMap((s) => [...s.querySelectorAll('.hd-win__row-open')]);
    expect(rows).toHaveLength(3);
    rows[1].click();
    expect(openDay).toHaveBeenCalledWith(DAILY[1]);
    // Without a way to open one, the days are rows as before.
    const plain = weatherSheet('weather.home', () => ({ daily: DAILY, hourly: HOURLY }), () => '');
    plain.paint({ 'weather.home': { state: 'rainy', attributes: { temperature: 11 } } });
    expect(plain.sections.some((s) => s.querySelector('.hd-win__row-open'))).toBe(false);
    vi.useRealTimers();
  });
});
