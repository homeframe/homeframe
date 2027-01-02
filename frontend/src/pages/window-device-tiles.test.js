// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _resetSurfaceManager } from '../core/surface-manager.js';
import { setResting } from '../core/rest.js';
import { pinClock } from '../../test-clock.js';
import { tileValue } from './window-tiles.js';
import { PAGE_RETURN_MS, SWIPE_PX } from './window-pages.js';
import { alarmSheet, vacuumSheet } from './window-device-sheets.js';
import { formatMoney } from '../widgets/energy.js';

/* Tiles for any device (core/device-tiles.js), quiet until it matters, and a
 * board with more tiles than its row: a second page, a swipe away. */

beforeEach(() => {
  _resetSurfaceManager();
  pinClock('2026-12-22T14:00:00');
});

const at = (iso) => new Date(iso).toISOString();

describe('what each kind of tile says', () => {
  it('a sensor: its number and unit, or its words; a binary sensor calmly, unless it matters', () => {
    const temp = { entity_id: 'sensor.t', state: '70.46', attributes: { unit_of_measurement: '°F' } };
    expect(tileValue({ kind: 'sensor', entity: 'sensor.t' }, { 'sensor.t': temp })).toMatchObject({ value: '70.5', unit: '°F' });
    const watts = { entity_id: 'sensor.e', state: '1234.5', attributes: { unit_of_measurement: 'kWh' } };
    expect(tileValue({ kind: 'sensor', entity: 'sensor.e' }, { 'sensor.e': watts })).toMatchObject({ value: '1235', unit: ' kWh' });
    const door = { state: 'on', attributes: { device_class: 'door' } };
    expect(tileValue({ kind: 'sensor', entity: 'binary_sensor.d' }, { 'binary_sensor.d': door })).toMatchObject({ value: 'Open', attention: false });
    const leak = { entity_id: 'binary_sensor.l', state: 'on', attributes: { device_class: 'moisture' } };
    expect(tileValue({ kind: 'sensor', entity: 'binary_sensor.l' }, { 'binary_sensor.l': leak })).toMatchObject({ value: 'Wet', attention: true });
    const dry = { ...leak, state: 'off' };
    expect(tileValue({ kind: 'sensor', entity: 'binary_sensor.l' }, { 'binary_sensor.l': dry })).toMatchObject({ value: 'Dry', attention: false });
    expect(tileValue({ kind: 'sensor', entity: 'sensor.gone' }, {})).toEqual({ value: '—' });
  });

  it('a switch is lit when on', () => {
    expect(tileValue({ kind: 'switch', entity: 'switch.c' }, { 'switch.c': { state: 'on' } })).toMatchObject({ value: 'On', on: true });
    expect(tileValue({ kind: 'switch', entity: 'switch.c' }, { 'switch.c': { state: 'off' } })).toMatchObject({ value: 'Off', on: false });
  });

  it('a lock is quiet locked, and asks for a look unlocked or jammed', () => {
    const lock = (state) => tileValue({ kind: 'lock', entity: 'lock.b' }, { 'lock.b': { state } });
    expect(lock('locked')).toMatchObject({ value: 'Locked', attention: false });
    expect(lock('unlocked')).toMatchObject({ value: 'Unlocked', attention: true });
    expect(lock('jammed').attention).toBe(true);
  });

  it('power now, in W or kW', () => {
    const plug = (state, unit = 'W') => ({ 'sensor.p': { state, attributes: { unit_of_measurement: unit, device_class: 'power' } } });
    expect(tileValue({ kind: 'power', entity: 'sensor.p' }, plug('412.3'))).toMatchObject({ value: '412', unit: ' W', on: true });
    expect(tileValue({ kind: 'power', entity: 'sensor.p' }, plug('2.46', 'kW'))).toMatchObject({ value: '2.5', unit: ' kW' });
    expect(tileValue({ kind: 'power', entity: 'sensor.p' }, plug('unavailable'))).toEqual({ value: '—' });
  });

  it('an appliance says "Done" when it finishes, and only then asks for a look', () => {
    const tile = { kind: 'appliance', entity: 'binary_sensor.washer' };
    const running = tileValue(tile, { 'binary_sensor.washer': { state: 'on', last_changed: at('2026-12-22T13:00:00') } }, { memory: {} });
    expect(running).toMatchObject({ value: 'Running', on: true });
    expect(running.attention).toBeFalsy();
    const done = tileValue(tile, { 'binary_sensor.washer': { state: 'off', last_changed: at('2026-12-22T13:50:00') } }, { memory: {} });
    expect(done).toMatchObject({ value: 'Done', attention: true, done: true });
    const seen = tileValue(tile, { 'binary_sensor.washer': { state: 'off', last_changed: at('2026-12-22T13:50:00') } }, { memory: { seen: Date.now() } });
    expect(seen).toMatchObject({ value: 'Off' });
  });

  it('a vacuum and an alarm', () => {
    expect(tileValue({ kind: 'vacuum', entity: 'vacuum.r' }, { 'vacuum.r': { state: 'cleaning' } })).toMatchObject({ value: 'Cleaning', on: true, attention: false });
    expect(tileValue({ kind: 'vacuum', entity: 'vacuum.r' }, { 'vacuum.r': { state: 'error' } }).attention).toBe(true);
    const alarm = (state) => tileValue({ kind: 'alarm', entity: 'alarm_control_panel.h' }, { 'alarm_control_panel.h': { state } });
    expect(alarm('disarmed')).toMatchObject({ value: 'Disarmed', on: false, attention: false });
    expect(alarm('armed_away')).toMatchObject({ value: 'Armed away', on: true, attention: false });
    expect(alarm('triggered').attention).toBe(true);
  });

  it('energy: today’s use and cost, as the energy card says them', () => {
    const summary = { configured: true, consumption: { today: 12.44, week: 80, unit: 'kWh' }, cost: { today: 3.1, week: 20, currency: 'USD' } };
    // The cost takes the machine's money format ($3.10 on en-US, US$3.10 on en-GB).
    const money = formatMoney(3.1, 'USD');
    expect(tileValue({ kind: 'energy' }, {}, { energy: summary })).toEqual({ value: '12.4', unit: ` kWh · ${money}` });
    expect(tileValue({ kind: 'energy' }, {}, { energy: { configured: false } })).toEqual({ value: 'Not set up' });
    expect(tileValue({ kind: 'energy' }, {}, { energy: null })).toEqual({ value: '—' });
  });
});

describe('the sheets behind them', () => {
  it('a vacuum: start while docked, pause while cleaning, dock while out', () => {
    const calls = [];
    const live = { states: { 'vacuum.r': { state: 'docked', attributes: { battery_level: 80, friendly_name: 'Rosie' } } }, callService: (...args) => calls.push(args) };
    const sheet = vacuumSheet(live, 'vacuum.r');
    const root = document.createElement('div');
    root.append(...sheet.sections);
    sheet.paint(live.states);
    const button = (words) => [...root.querySelectorAll('button')].find((b) => b.textContent === words);
    expect(root.textContent).toContain('Battery 80%');
    expect(button('Dock').hidden).toBe(true);
    button('Start').click();
    sheet.paint({ 'vacuum.r': { state: 'cleaning', attributes: {} } });
    expect(button('Start').hidden).toBe(true);
    button('Pause').click();
    button('Dock').click();
    expect(calls.map(([d, s]) => `${d}.${s}`)).toEqual(['vacuum.start', 'vacuum.pause', 'vacuum.return_to_base']);
  });

  it('an alarm: the code goes with the call, never on the glass', () => {
    const calls = [];
    const state = { state: 'armed_away', attributes: { code_format: 'number', supported_features: 3, friendly_name: 'House' } };
    const live = { states: { 'alarm_control_panel.h': state }, callService: (...args) => calls.push(args) };
    const sheet = alarmSheet(live, 'alarm_control_panel.h');
    const root = document.createElement('div');
    root.append(...sheet.sections);
    sheet.paint(live.states);
    const button = (words) => [...root.querySelectorAll('button')].find((b) => b.textContent === words);
    // No code yet: nothing is sent.
    button('Disarm').click();
    expect(calls).toEqual([]);
    expect(root.textContent).toContain('Enter the code first.');
    for (const digit of '1234') button(digit).click();
    expect(root.querySelector('.hd-win__alarm-code').textContent).toBe('••••');
    expect(root.querySelector('.hd-win__big').textContent).not.toContain('1234');
    button('Disarm').click();
    expect(calls).toEqual([['alarm_control_panel', 'alarm_disarm', { target: { entity_id: 'alarm_control_panel.h' }, serviceData: { code: '1234' } }]]);
    // Disarmed: the arming buttons it has, and no Disarm.
    sheet.paint({ 'alarm_control_panel.h': { ...state, state: 'disarmed' } });
    expect(button('Arm home').hidden).toBe(false);
    expect(button('Arm night').hidden).toBe(true);
    expect(button('Disarm').hidden).toBe(true);
  });

  it('an alarm that asks no code takes a second tap to disarm', () => {
    const calls = [];
    const live = { states: { 'alarm_control_panel.h': { state: 'armed_home', attributes: {} } }, callService: (...args) => calls.push(args) };
    const sheet = alarmSheet(live, 'alarm_control_panel.h');
    const root = document.createElement('div');
    root.append(...sheet.sections);
    sheet.paint(live.states);
    const disarm = [...root.querySelectorAll('button')].find((b) => b.textContent === 'Disarm');
    disarm.click();
    expect(calls).toEqual([]);
    expect(disarm.textContent).toBe('Tap again to disarm');
    disarm.click();
    expect(calls.map(([d, s, body]) => [d, s, body.serviceData])).toEqual([['alarm_control_panel', 'alarm_disarm', {}]]);
    sheet.destroy();
  });
});

/* --- a second page --------------------------------------------------------- */

const many = (n) => Array.from({ length: n }, (_, i) => ({ kind: 'switch', entity: `switch.s${i + 1}`, label: `S${i + 1}` }));
const switches = (n) => Object.fromEntries(many(n).map((t) => [t.entity, { state: 'off', attributes: {} }]));

const mounted = [];
async function mount(tiles, { arrange = null, callService = () => {} } = {}) {
  const { default: widget } = await import('./window.js');
  const root = widget.render({ states: switches(tiles.length), config: { tiles }, dashboard: { id: 'kitchen', arrange }, callService });
  document.body.append(root);
  mounted.push(root);
  return root;
}
afterEach(() => {
  for (const root of mounted.splice(0)) {
    root._face?.destroy();
    root.remove();
  }
  vi.useRealTimers();
});

const labels = (root) => [...root.querySelectorAll('.hd-win__tiles > .hd-win__tile')].map((t) => t.querySelector('.hd-win__tile-label span').textContent);
const dot = (root) => [...root.querySelectorAll('.hd-win__page-dot')].findIndex((d) => d.classList.contains('is-current'));
/* jsdom has no PointerEvent: a MouseEvent with a pointer's own fields. */
const pointer = (type, x, y) => Object.assign(new MouseEvent(type, { bubbles: true, clientX: x, clientY: y }), { pointerId: 1, isPrimary: true });
function swipe(node, dx, dy = 0) {
  node.dispatchEvent(pointer('pointerdown', 400, 300));
  node.dispatchEvent(pointer('pointerup', 400 + dx, 300 + dy));
}

describe('a board with more tiles than its row', () => {
  it('six tiles or fewer: one page, no dots, as before', async () => {
    const root = await mount(many(6));
    expect(labels(root)).toEqual(['S1', 'S2', 'S3', 'S4', 'S5', 'S6']);
    expect(root.querySelector('.hd-win__pages')).toBe(null);
  });

  it('the rest on a second page, a swipe away, and back', async () => {
    const root = await mount(many(8));
    const row = root.querySelector('.hd-win__tiles');
    expect(labels(root)).toEqual(['S1', 'S2', 'S3', 'S4', 'S5', 'S6']);
    expect(root.querySelectorAll('.hd-win__page-dot')).toHaveLength(2);
    expect(dot(root)).toBe(0);
    swipe(row, -(SWIPE_PX + 10));
    expect(labels(root)).toEqual(['S7', 'S8']);
    expect(dot(root)).toBe(1);
    expect(root.querySelector('.hd-win__pages').textContent).toContain('Page 2 of 2');
    // A short drag, or one that is mostly down, is not a swipe.
    swipe(row, 20);
    swipe(row, 80, 200);
    expect(labels(root)).toEqual(['S7', 'S8']);
    swipe(row, SWIPE_PX + 10);
    expect(labels(root)).toEqual(['S1', 'S2', 'S3', 'S4', 'S5', 'S6']);
  });

  it('the tap a swipe ends on is not a press', async () => {
    const calls = [];
    const root = await mount(many(8), { callService: (...args) => calls.push(args) });
    const first = root.querySelector('.hd-win__tile');
    swipe(first, -(SWIPE_PX + 10));
    first.click();
    expect(calls).toEqual([]);
  });

  it('a tile put on page 2 is there; sizes stay per page', async () => {
    const root = await mount(many(3), { arrange: { order: [], tiles: { 'switch:switch.s1': { page: 2, size: 'l' } } } });
    expect(labels(root)).toEqual(['S2', 'S3']);
    expect(root.querySelector('.hd-win__tiles').classList.contains('is-sized')).toBe(false);
    swipe(root.querySelector('.hd-win__tiles'), -(SWIPE_PX + 10));
    expect(labels(root)).toEqual(['S1']);
    expect(root.querySelector('.hd-win__tiles').classList.contains('is-sized')).toBe(true);
  });

  it('the keys: Page Down, and the arrows past the end of the row', async () => {
    const root = await mount(many(8));
    document.body.focus();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'PageDown', bubbles: true }));
    expect(labels(root)).toEqual(['S7', 'S8']);
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'PageUp', bubbles: true }));
    const tiles = [...root.querySelectorAll('.hd-win__tiles > .hd-win__tile')];
    tiles[5].focus();
    tiles[5].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(labels(root)).toEqual(['S7', 'S8']);
    expect(document.activeElement.textContent).toContain('S7');
    document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(labels(root)[5]).toBe('S6');
    expect(document.activeElement.textContent).toContain('S6');
  });

  it('goes back to the calm first page after a minute alone, and at rest', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    const root = await mount(many(8));
    swipe(root.querySelector('.hd-win__tiles'), -(SWIPE_PX + 10));
    expect(dot(root)).toBe(1);
    vi.advanceTimersByTime(PAGE_RETURN_MS + 10);
    expect(dot(root)).toBe(0);
    swipe(root.querySelector('.hd-win__tiles'), -(SWIPE_PX + 10));
    setResting(true);
    expect(dot(root)).toBe(0);
    setResting(false);
  });
});
