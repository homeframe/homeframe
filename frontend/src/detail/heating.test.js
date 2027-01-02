/**
 * A thermostat's weekly schedule on its detail screen (#398): nothing drawn
 * where the house does not show one, the plan read-only for a profile that may
 * not set the heating, big − and + steps that are a draft until Save, and a
 * grown-up's PIN asked for when the house locked it. A made-up thermostat.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  fromMinutes,
  mountHeatingSchedule,
  newChange,
  reshape,
  statusLine,
  stepTime,
  todayKey,
  toMinutes,
} from './heating.js';

const HALL = 'climate.hallway';

/** Plain pieces: each screen brings its own look (entity.js, window-sheets.js, window-app.js). */
function button(words, onPress, label = null) {
  const node = document.createElement('button');
  node.type = 'button';
  node.textContent = words;
  if (label) node.setAttribute('aria-label', label);
  node.addEventListener('click', onPress);
  return node;
}
const KIT = {
  section(title, children) {
    const node = document.createElement('section');
    node.append(Object.assign(document.createElement('h2'), { textContent: title }), ...children);
    return node;
  },
  choice(label, options, current, onPick) {
    const group = document.createElement('div');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', label);
    group.append(...options.map(([value, words]) => {
      const node = button(words, () => onPick(value));
      node.className = 'chip';
      node.setAttribute('aria-pressed', String(value === current));
      return node;
    }));
    return group;
  },
  step: (glyph, label, onPress) => Object.assign(button(glyph, onPress, label), { className: 'step' }),
  action: (words, onPress, _primary, label) => button(words, onPress, label),
};

function view(extra = {}) {
  return {
    enabled: true,
    visible: true,
    can_edit: true,
    refusal: null,
    needs_pin: false,
    unit: 'F',
    step: 1,
    min: 45,
    max: 90,
    changes_max: 6,
    away: { mode: 'keep', temp: 60 },
    schedule: {
      on: true,
      by_day: false,
      days: {
        weekdays: [{ at: '06:30', temp: 68 }, { at: '22:00', temp: 62 }],
        weekend: [{ at: '08:00', temp: 68 }],
      },
    },
    status: { away: false, now: { temp: 68, why: 'schedule' }, next: { at: '2026-12-30T22:00', temp: 62, in_days: 0 }, held: false },
    ...extra,
  };
}

async function mount(answer, deps = {}) {
  const host = document.createElement('div');
  document.body.append(host);
  const get = vi.fn().mockResolvedValue(answer);
  const send = deps.send ?? vi.fn();
  const askPin = deps.askPin ?? vi.fn();
  const shown = await mountHeatingSchedule(host, HALL, { kit: KIT, get, send, askPin });
  return { host, get, send, askPin, shown };
}

const press = (host, label) => {
  const button = [...host.querySelectorAll('button')].find(
    (b) => b.getAttribute('aria-label') === label || b.textContent === label,
  );
  if (!button) throw new Error(`no button ${label}`);
  button.click();
  return button;
};

afterEach(() => {
  document.body.replaceChildren();
});

describe('the helpers', () => {
  it('moves a time by half an hour, past the times the day has, across midnight', () => {
    const plan = [{ at: '06:30', temp: 68 }, { at: '07:00', temp: 66 }];
    expect(stepTime(plan, 0, 1)).toBe('07:30');
    expect(stepTime([{ at: '23:30', temp: 62 }], 0, 1)).toBe('00:00');
    expect(fromMinutes(toMinutes('00:00') - 30)).toBe('23:30');
  });

  it('adds a change an hour after the last, at its temperature', () => {
    expect(newChange([{ at: '06:30', temp: 68 }], 60)).toEqual({ at: '07:30', temp: 68 });
    expect(newChange([], 60)).toEqual({ at: '07:00', temp: 60 });
  });

  it('turns the weekdays and the weekend into each day, and back', () => {
    const each = reshape(view().schedule.days, true);
    expect(each.fri).toEqual(view().schedule.days.weekdays);
    expect(each.sun).toEqual(view().schedule.days.weekend);
    expect(reshape(each, false)).toEqual(view().schedule.days);
  });

  it("picks today's plan", () => {
    // 2026-12-30 is a Wednesday; 2027-01-02 a Saturday.
    expect(todayKey(false, new Date(2026, 11, 30, 12))).toBe('weekdays');
    expect(todayKey(false, new Date(2027, 0, 2, 12))).toBe('weekend');
    expect(todayKey(true, new Date(2026, 11, 30, 12))).toBe('wed');
  });

  it('says what happens next, held, away and off', () => {
    expect(statusLine(view())).toBe('Next: 62° at 10:00 PM');
    expect(statusLine(view({ status: { ...view().status, held: true } }))).toBe('Held at the thermostat until 10:00 PM');
    expect(statusLine(view({ status: { ...view().status, next: { at: '2026-12-31T06:30', temp: 68, in_days: 1 } } })))
      .toBe('Next: 68° tomorrow at 6:30 AM');
    expect(statusLine(view({ away: { mode: 'temp', temp: 58 }, status: { away: true } })))
      .toBe('Everyone is out: 58° until someone is back');
    expect(statusLine(view({ schedule: { ...view().schedule, on: false } }))).toMatch(/schedule is off/);
  });
});

describe('the schedule on the screen', () => {
  it('draws nothing where the house does not show it', async () => {
    for (const answer of [{ enabled: false }, { enabled: true, visible: false }]) {
      const { host, shown } = await mount(answer);
      expect(shown).toBeNull();
      expect(host.children).toHaveLength(0);
    }
    const host = document.createElement('div');
    expect(await mountHeatingSchedule(host, HALL, { kit: KIT, get: vi.fn().mockRejectedValue(new Error('404')) })).toBeNull();
  });

  it('shows the plan without buttons to a profile that may not change it', async () => {
    const { host } = await mount(view({ can_edit: false, refusal: 'ask_adult' }));
    expect(host.textContent).toContain('Ask a grown-up to change the schedule.');
    expect(host.querySelector('.step')).toBeNull();
    expect(host.querySelector('.hd-heat__change--read')).not.toBeNull();
  });

  it('keeps steps as a draft until Save, and sends the plan sorted', async () => {
    const saved = view();
    saved.schedule.days.weekdays[0].temp = 70;
    const send = vi.fn().mockResolvedValue(saved);
    const { host } = await mount(view(), { send });
    // Weekdays, whatever day the test runs on.
    press(host, 'Weekdays');
    press(host, 'Warmer than 68°');
    press(host, 'Warmer than 69°');
    expect(send).not.toHaveBeenCalled();
    expect(host.textContent).toContain('70°');
    press(host, 'Save');
    await vi.waitFor(() => expect(send).toHaveBeenCalled());
    const [method, url, body] = send.mock.calls[0];
    expect([method, url]).toEqual(['PUT', `/api/heating/thermostats/${HALL}`]);
    expect(body.days.weekdays).toEqual([{ at: '06:30', temp: 70 }, { at: '22:00', temp: 62 }]);
    expect(body).not.toHaveProperty('pin');
    await vi.waitFor(() => expect(host.textContent).toContain('Saved'));
    // Saved: no Save button until something changes again.
    expect([...host.querySelectorAll('button')].some((b) => b.textContent === 'Save')).toBe(false);
  });

  it('asks for a grown-up\'s PIN when the house locked it, and says a wrong one', async () => {
    const send = vi.fn().mockRejectedValue(Object.assign(new Error('no'), { code: 'pin_wrong' }));
    const askPin = vi.fn().mockResolvedValue('1234');
    const { host } = await mount(view({ needs_pin: true }), { send, askPin });
    press(host, 'Schedule off');
    press(host, 'Save');
    await vi.waitFor(() => expect(send).toHaveBeenCalled());
    expect(askPin).toHaveBeenCalledWith("A grown-up's PIN to change the schedule", { requirePin: true });
    expect(send.mock.calls[0][2]).toMatchObject({ on: false, pin: '1234' });
    await vi.waitFor(() => expect(host.textContent).toContain("That PIN is not a grown-up's"));
  });

  it('sends nothing when the PIN is not given', async () => {
    const send = vi.fn();
    const { host } = await mount(view({ needs_pin: true }), { send, askPin: vi.fn().mockResolvedValue(false) });
    press(host, 'Schedule off');
    press(host, 'Save');
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(send).not.toHaveBeenCalled();
  });

  it('makes a schedule where there is none yet', async () => {
    const send = vi.fn().mockResolvedValue(view());
    const { host } = await mount(view({ schedule: null, status: null }), { send });
    expect(host.textContent).toContain('No schedule for this thermostat yet.');
    press(host, 'Make a schedule');
    await vi.waitFor(() => expect(send).toHaveBeenCalledWith('PUT', `/api/heating/thermostats/${HALL}`, { on: true, by_day: false }));
    await vi.waitFor(() => expect(host.querySelector('.hd-heat__change')).not.toBeNull());
  });

  it('keeps the focus on the step that was pressed when the section is drawn again', async () => {
    const { host } = await mount(view());
    press(host, 'Weekdays');
    const warmer = [...host.querySelectorAll('button')].find((b) => b.getAttribute('aria-label') === 'Warmer than 68°');
    warmer.focus();
    warmer.click();
    expect(document.activeElement?.getAttribute('aria-label')).toBe('Warmer than 69°');
  });

  it('adds and removes a change, at most six a day, and switches to each day', async () => {
    const { host } = await mount(view());
    press(host, 'Weekend');
    expect(host.querySelectorAll('.hd-heat__change')).toHaveLength(1);
    for (let i = 0; i < 5; i += 1) press(host, 'Add a change');
    expect(host.querySelectorAll('.hd-heat__change')).toHaveLength(6);
    expect([...host.querySelectorAll('button')].some((b) => b.textContent === 'Add a change')).toBe(false);
    press(host, 'Remove the change at 8:00 AM');
    expect(host.querySelectorAll('.hd-heat__change')).toHaveLength(5);
    press(host, 'Each day');
    expect(host.querySelectorAll('[aria-label="Which days"] .chip')).toHaveLength(7);
  });
});
