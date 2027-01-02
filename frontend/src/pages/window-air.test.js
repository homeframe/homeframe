// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';

import { getLocale, registerCatalog, setLocale } from '../core/i18n.js';
import german from '../i18n/de/screens.json';
import germanOnDemand from '../i18n/de/ondemand.json';
import arabic from '../i18n/ar/screens.json';
import arabicOnDemand from '../i18n/ar/ondemand.json';
import japanese from '../i18n/ja/screens.json';
import japaneseOnDemand from '../i18n/ja/ondemand.json';
import chinese from '../i18n/zh/screens.json';
import chineseOnDemand from '../i18n/zh/ondemand.json';
import traditional from '../i18n/zh-Hant/screens.json';
import traditionalOnDemand from '../i18n/zh-Hant/ondemand.json';
import { airLines, airText } from './window-air.js';
import { installGlance } from './window-glance.js';

// The air, pollen and UV on the glance (#350), as the server's notices
// (backend air/levels.py) say them. Made-up house throughout.
const strip = (text) => text.replace(/[⁦-⁩]/g, '');

describe('the air lines', () => {
  const was = getLocale();
  afterEach(async () => { await setLocale(was); });

  it('says each kind of notice in plain words', () => {
    expect(airText({ kind: 'outdoor', band: 'unhealthy', aqi: 162 })).toBe('Air unhealthy, keep windows shut · AQI 162');
    expect(airText({ kind: 'outdoor', band: 'sensitive', aqi: 120 })).toBe('Air poor for sensitive groups · AQI 120');
    expect(strip(airText({ kind: 'indoor', band: 'unhealthy', aqi: 154, room: 'Kitchen' }))).toBe('Kitchen: air poor · AQI 154');
    expect(airText({ kind: 'indoor', band: 'unhealthy', aqi: 154 })).toBe('Indoor air poor · AQI 154');
    expect(strip(airText({ kind: 'stuffy', ppm: 1400, room: 'Bedroom' }))).toBe('Bedroom: stuffy, open a window');
    expect(airText({ kind: 'pollen', band: 'high', pollen: 'grass' })).toBe('Grass pollen high today');
    expect(airText({ kind: 'pollen', band: 'very_high', pollen: '' })).toBe('Pollen very high today');
    expect(airText({ kind: 'uv', band: 'high', uv: 7 })).toBe('UV high (7), wear sunscreen');
    expect(airText({ kind: 'uv', band: 'low', uv: 1 })).toBe('');
    expect(airText({ kind: 'smoke' })).toBe('');
    expect(airText(null)).toBe('');
  });

  it('keeps the most pressing, and in the morning adds the day’s from the brief', () => {
    const now = [{ kind: 'uv', band: 'high', uv: 6 }, { kind: 'outdoor', band: 'unhealthy', aqi: 160 }];
    expect(airLines(now).map(([, text]) => text)).toEqual(['Air unhealthy, keep windows shut · AQI 160']);
    expect(airLines(now, null, 2).map(([icon]) => icon)).toEqual(['window', 'sunRays']);
    const brief = [{ kind: 'pollen', band: 'high', pollen: 'tree' }, { kind: 'uv', band: 'very_high', uv: 9 }];
    expect(airLines([], brief, 2).map(([, text]) => text)).toEqual(['Tree pollen high today', 'UV very high (9), wear sunscreen']);
    // The reading now wins over the brief's of the same kind.
    expect(airLines(now, brief, 3).map(([, text]) => text).at(-1)).toBe('UV high (6), wear sunscreen');
    expect(airLines(null)).toEqual([]);
  });

  it('in German and Arabic', async () => {
    registerCatalog('de', german);
    await setLocale('de');
    expect(airText({ kind: 'pollen', band: 'high', pollen: 'grass' })).toBe('Gräserpollen heute stark');
    expect(airText({ kind: 'uv', band: 'very_high', uv: 9 })).toBe('UV sehr hoch (9), denk an Sonnencreme');
    registerCatalog('ar', arabic);
    await setLocale('ar');
    expect(airText({ kind: 'stuffy' })).toBe('الهواء خانق في الداخل، افتح نافذة');
  });
});

describe('the leftovers (#371)', () => {
  const was = getLocale();
  afterEach(async () => { await setLocale(was); });

  it('nudges a damp or dry room', () => {
    expect(strip(airText({ kind: 'damp', humidity: 68, room: 'Bathroom' }))).toBe('Bathroom: damp (68%), open a window');
    expect(airText({ kind: 'damp', humidity: 71 })).toBe('Damp inside (71%), open a window');
    expect(strip(airText({ kind: 'dry', humidity: 24, room: 'Bedroom' }))).toBe('Bedroom: dry air (24%), run a humidifier');
    expect(airLines([{ kind: 'dry', humidity: 24 }]).map(([icon]) => icon)).toEqual(['humidity']);
    // A stuffy room before a damp one, a damp one before a dry one, all before pollen.
    const rooms = [{ kind: 'pollen', band: 'high' }, { kind: 'dry', humidity: 24 }, { kind: 'damp', humidity: 70 }, { kind: 'stuffy' }];
    expect(airLines(rooms, null, 4).map(([, text]) => text.split(' ')[0])).toEqual(['Stuffy', 'Damp', 'Dry', 'Pollen']);
  });

  it('gives a kid one "outside today" hint, with its own picture, and none of the brief’s outside lines', () => {
    expect(airText({ kind: 'outside', hint: 'inside' })).toBe('Play inside today');
    expect(airText({ kind: 'outside', hint: 'sun' })).toBe('Hat and sunscreen to play outside');
    expect(airText({ kind: 'outside', hint: 'pollen' })).toBe('Lots of pollen outside today');
    expect(airText({ kind: 'outside', hint: '' })).toBe('');
    expect(airText({ kind: 'outside', hint: 'constructor' })).toBe('');
    const brief = [{ kind: 'pollen', band: 'high', pollen: 'tree' }, { kind: 'uv', band: 'very_high', uv: 9 }];
    const kid = [{ kind: 'outside', hint: 'sun' }, { kind: 'stuffy', room: 'Kids room' }];
    expect(airLines(kid, brief, 3).map(([icon, text]) => [icon, strip(text)])).toEqual([
      ['sunRays', 'Hat and sunscreen to play outside'], ['window', 'Kids room: stuffy, open a window']]);
    expect(airLines([{ kind: 'outside', hint: 'inside' }]).map(([icon]) => icon)).toEqual(['home']);
    // Nothing to say outside: no line, and still none of the brief's.
    expect(airLines([{ kind: 'outside', hint: '' }], brief, 2)).toEqual([]);
  });

  it('has the words in every language, not English', async () => {
    const merged = (screens, onDemand) => ({ ...screens, ...onDemand });
    const germanAll = merged(german, germanOnDemand);
    const keys = Object.keys(germanAll).filter((k) => k.startsWith('air.'));
    expect(keys).toHaveLength(44);
    for (const catalog of [merged(arabic, arabicOnDemand), merged(japanese, japaneseOnDemand),
      merged(chinese, chineseOnDemand), merged(traditional, traditionalOnDemand)]) {
      for (const key of keys) expect(catalog[key], key).toBeTruthy();
    }
    registerCatalog('de', germanAll);
    await setLocale('de');
    expect(airText({ kind: 'dry', humidity: 24 })).toBe('Trockene Luft drinnen (24 %), Luftbefeuchter an');
    expect(airText({ kind: 'outside', hint: 'inside' })).toBe('Heute drinnen spielen');
    registerCatalog('ja', merged(japanese, japaneseOnDemand));
    await setLocale('ja');
    expect(airText({ kind: 'pollen', band: 'high', pollen: 'tree' })).toBe('今日は樹木の花粉が多い');
    expect(airText({ kind: 'uv', band: 'high', uv: 7 })).toBe('紫外線強い（7）、日焼け止めを');
    registerCatalog('zh', merged(chinese, chineseOnDemand));
    await setLocale('zh');
    expect(airText({ kind: 'outdoor', band: 'unhealthy', aqi: 160 })).toBe('空气不健康，请关窗 · AQI 160');
    registerCatalog('zh-Hant', merged(traditional, traditionalOnDemand));
    await setLocale('zh-Hant');
    expect(airText({ kind: 'outside', hint: 'sun' })).toBe('出門戴帽子、擦防曬');
  });
});

describe('the air on the glance', () => {
  function lines({ air = [], height = 800 }) {
    const states = { 'weather.home': { state: 'cloudy', attributes: { temperature: 12 } } };
    const mk = () => document.createElement('div');
    const w = {
      config: { morning: false, weather: 'weather.home' },
      root: { classList: { toggle() {} }, clientHeight: height },
      timeNode: mk(), ampmNode: mk(), dateNode: mk(), linesNode: mk(), hoursNode: mk(), quietNode: mk(),
      live: { states, dashboard: {} }, alerts: [], hourly: [], daily: [], events: [], countdowns: [],
      trash: { when: 'today', recycling: false }, air,
      roomy: () => false, nowPlaying: () => null, changed: () => true,
    };
    installGlance(w);
    w.paintLines(states);
    return [...w.linesNode.children].map((node) => node.textContent);
  }

  it('sits under the weather, and a good day says nothing', () => {
    expect(lines({ air: [{ kind: 'uv', band: 'high', uv: 7 }] })).toEqual(
      ['12°, cloudy', 'UV high (7), wear sunscreen', 'Trash day today']);
    expect(lines({})).toEqual(['12°, cloudy', 'Trash day today']);
  });
});

describe('on the phone (#371)', () => {
  afterEach(() => { document.body.replaceChildren(); });

  it('says the most pressing line in the status card', async () => {
    const { phonePart } = await import('./window-phone-lazy.js');
    await phonePart.load();
    const { default: widget } = await import('./window.js');
    const root = widget.render({
      states: { 'person.alex': { state: 'home', attributes: { friendly_name: 'Alex' } } },
      config: { face: 'phone', tiles: [], people: { entities: ['person.alex'] }, morning: false },
      api: {
        air: async () => [{ kind: 'outdoor', band: 'unhealthy', aqi: 160 }, { kind: 'uv', band: 'high', uv: 7 }],
        brief: async () => ({ person: { entity_id: 'person.alex', id: 'person_alex', name: 'Alex' }, events: [] }),
      },
      callService: () => {},
    });
    document.body.append(root);
    for (let i = 0; i < 8; i += 1) await Promise.resolve();
    const said = [...root.querySelectorAll('.hd-ph__status .hd-ph__line')].map((node) => node.textContent);
    expect(said).toEqual(['Air unhealthy, keep windows shut · AQI 160']);
    root._destroy?.();
  });
});
