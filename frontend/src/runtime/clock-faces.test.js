// The clock faces (#308): each face's words and hands, the house's clock, and
// how the screensaver picks, loads and turns them.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { _resetBootLook } from '../core/boot-look.js';
import { _resetClockFormat, setClockFormat } from '../core/format.js';
import { setLocale } from '../core/i18n.js';
import { setRestFace } from '../core/rest.js';
import { ScreensaverHost, loadClockFace, restFaces } from './screensaver.js';
import { faceFor } from './clock-faces/index.js';
import { clockParts, timeParts } from './clock-faces/common.js';
import { handAngles } from './clock-faces/analog.js';
import { timeInWords } from './clock-faces/word.js';
import { build as buildFlip } from './clock-faces/flip.js';

beforeAll(async () => {
  await restFaces.load();
  await Promise.all(['big', 'analog', 'word', 'flip', 'night'].map(loadClockFace));
});

const bootLook = new Map();
beforeEach(() => {
  bootLook.clear();
  _resetBootLook({ storage: { getItem: (k) => bootLook.get(k) ?? null, setItem: (k, v) => bootLook.set(k, v) } });
  _resetClockFormat();
});
afterEach(() => {
  _resetClockFormat();
  setLocale('en');
});

const at = (h, m) => ({ hour: h, minute: m });

describe('the word clock', () => {
  it('says the time to the nearest five minutes, the way a person says it', () => {
    expect(timeInWords(at(10, 0)).words).toBe('ten o’clock');
    expect(timeInWords(at(10, 7)).words).toBe('five past ten');
    expect(timeInWords(at(10, 15)).words).toBe('quarter past ten');
    expect(timeInWords(at(22, 26)).words).toBe('twenty-five past ten');
    expect(timeInWords(at(10, 30)).words).toBe('half past ten');
    expect(timeInWords(at(10, 45)).words).toBe('quarter to eleven');
    expect(timeInWords(at(10, 52)).words).toBe('ten to eleven');
    expect(timeInWords(at(10, 58)).words).toBe('eleven o’clock');
    expect(timeInWords(at(10, 15)).lead).toBe('It’s');
  });

  it('names noon and midnight, and the part of the day otherwise', () => {
    expect(timeInWords(at(12, 1))).toEqual({ lead: 'It’s', words: 'noon', period: '' });
    expect(timeInWords(at(23, 58))).toEqual({ lead: 'It’s', words: 'midnight', period: '' });
    expect(timeInWords(at(7, 20)).period).toBe('in the morning');
    // 11:45 is still the morning, though it names twelve.
    expect(timeInWords(at(11, 45))).toMatchObject({ words: 'quarter to twelve', period: 'in the morning' });
    expect(timeInWords(at(15, 10)).period).toBe('in the afternoon');
    expect(timeInWords(at(19, 30)).period).toBe('in the evening');
    expect(timeInWords(at(0, 40))).toMatchObject({ words: 'twenty to one', period: 'at night' });
  });

  it('is English only: a screen in another language gets the big time', () => {
    expect(faceFor('word', 'en-US')).toBe('word');
    expect(faceFor('word', 'de')).toBe('big');
    expect(faceFor('flip', 'de')).toBe('flip');
    expect(faceFor('sundial', 'en')).toBe('big');
  });
});

describe('the analog hands', () => {
  it('turn from twelve, the hour hand with the minutes', () => {
    expect(handAngles(at(3, 0))).toEqual({ hour: 90, minute: 0 });
    expect(handAngles(at(15, 30))).toEqual({ hour: 105, minute: 180 });
    expect(handAngles(at(0, 45)).minute).toBe(270);
  });
});

describe('the house’s clock', () => {
  const instant = new Date('2026-12-24T18:05:00Z');

  it('reads the hour and minute in the house’s zone, not the device’s', () => {
    setClockFormat({ zone: 'America/New_York' });
    expect(clockParts(instant)).toEqual({ hour: 13, minute: 5 });
    setClockFormat({ zone: 'Asia/Tokyo' });
    expect(clockParts(instant)).toEqual({ hour: 3, minute: 5 });
  });

  it('writes 12 or 24 hours as the house says, the meridiem apart', () => {
    setClockFormat({ hour12: true, zone: 'America/New_York' });
    expect(timeParts(instant)).toEqual({ digits: '1:05', period: 'PM' });
    setClockFormat({ hour12: false, zone: 'America/New_York' });
    expect(timeParts(instant)).toEqual({ digits: '13:05', period: '' });
  });
});

describe('the flip clock', () => {
  it('turns only the cards whose digit changed, and rebuilds on a new shape', () => {
    setClockFormat({ hour12: true, zone: 'UTC' });
    const face = buildFlip();
    face.paint(new Date('2026-12-24T09:58:00Z'));
    const cards = () => [...face.node.querySelectorAll('.hd-cface__cards > *')];
    expect(cards().map((c) => c.textContent).join('')).toBe('9:58');
    const [hour, , tens] = cards();
    face.paint(new Date('2026-12-24T09:59:00Z'));
    // The same nodes, one digit changed, no card left folded.
    expect(cards()[0]).toBe(hour);
    expect(cards()[2]).toBe(tens);
    expect(cards().map((c) => c.textContent).join('')).toBe('9:59');
    expect(face.node.querySelector('.is-turning')).toBeNull();
    face.paint(new Date('2026-12-24T10:00:00Z'));
    expect(cards().map((c) => c.textContent).join('')).toBe('10:00');
    expect(face.node.querySelector('.hd-cface__period').textContent).toBe('AM');
  });
});

describe('a resting screen on a clock face', () => {
  let mount;
  let host;
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-24T18:05:30Z'));
    setClockFormat({ hour12: true, zone: 'UTC' });
    mount = document.createElement('div');
    document.body.append(mount);
  });
  afterEach(() => {
    host?.destroy();
    mount.remove();
    vi.useRealTimers();
  });

  const layer = () => mount.querySelector('.hd-screensaver');

  it('draws each face it is asked for, on the clock layer', () => {
    host = new ScreensaverHost(mount);
    for (const face of ['big', 'analog', 'word', 'flip', 'night']) {
      host.enter({ mode: 'clock', face });
      expect(layer().classList.contains('hd-screensaver--clock')).toBe(true);
      expect(layer().dataset.face).toBe(face);
      expect(layer().querySelectorAll(`.hd-cface--${face}`)).toHaveLength(1);
    }
    expect(layer().querySelector('.hd-cface__digits').textContent).toBe('6:05');
  });

  it('no face, or the classic one, is the clock it always was', () => {
    host = new ScreensaverHost(mount);
    host.enter({ mode: 'clock' });
    expect(layer().querySelector('.hd-screensaver__time')).not.toBeNull();
    expect(layer().querySelector('.hd-cface')).toBeNull();
    host.enter({ mode: 'clock', face: 'classic' });
    expect(layer().querySelector('.hd-cface')).toBeNull();
  });

  it('turns on the minute and not between', () => {
    host = new ScreensaverHost(mount);
    host.enter({ mode: 'clock', face: 'big' });
    const digits = () => layer().querySelector('.hd-cface__digits').textContent;
    expect(digits()).toBe('6:05');
    vi.advanceTimersByTime(20_000);
    expect(digits()).toBe('6:05');
    vi.advanceTimersByTime(10_000);
    expect(digits()).toBe('6:06');
    // One timer, re-armed onto each minute: no per-second loop.
    expect(vi.getTimerCount()).toBe(1);
  });

  it('a picked face is drawn over a window board, which otherwise rests as itself', () => {
    const release = setRestFace('window');
    try {
      host = new ScreensaverHost(mount);
      host.enter({ mode: 'clock' });
      expect(host.mode).toBe('window');
      host.enter({ mode: 'clock', face: 'analog' });
      expect(host.mode).toBe('clock');
      expect(layer().querySelector('.hd-cface--analog')).not.toBeNull();
      // Time and date picked by name is a pick too: the classic clock, over the board.
      host.enter({ mode: 'clock', face: 'classic' });
      expect(host.mode).toBe('clock');
      expect(layer().querySelector('.hd-screensaver__time')).not.toBeNull();
    } finally {
      release();
    }
  });

  it('a re-asserted face is left up; another face replaces it', () => {
    host = new ScreensaverHost(mount);
    host.enter({ mode: 'clock', face: 'flip' });
    const first = layer();
    host.enter({ mode: 'clock', face: 'flip' });
    expect(layer()).toBe(first);
    host.enter({ mode: 'clock', face: 'word' });
    expect(layer()).not.toBe(first);
    expect(mount.querySelectorAll('.hd-screensaver')).toHaveLength(1);
    expect(layer().querySelector('.hd-cface__words').textContent).toBe('five past six');
  });

  it('the word clock in another language is the big time', () => {
    setLocale('de');
    host = new ScreensaverHost(mount);
    host.enter({ mode: 'clock', face: 'word' });
    expect(layer().querySelector('.hd-cface--big')).not.toBeNull();
    expect(layer().querySelector('.hd-cface--word')).toBeNull();
  });

  it('waking stops the face’s minute', () => {
    host = new ScreensaverHost(mount);
    host.enter({ mode: 'clock', face: 'night' });
    host.exit();
    expect(vi.getTimerCount()).toBe(0);
    expect(layer()).toBeNull();
  });
});

describe('a face is fetched the first time a screen rests on it', () => {
  it('the clock layer is up at once, and takes the face when it lands, once', async () => {
    vi.resetModules();
    const fresh = await import('./screensaver.js');
    const mount = document.createElement('div');
    document.body.append(mount);
    const host = new fresh.ScreensaverHost(mount);
    try {
      host.enter({ mode: 'clock', face: 'flip' });
      expect(host.active).toBe(true);
      expect(mount.querySelector('.hd-screensaver--clock')).not.toBeNull();
      expect(mount.querySelector('.hd-cface')).toBeNull();
      // Asked again while it loads: still one face when it lands.
      host.enter({ mode: 'clock', face: 'flip' });
      await fresh.loadClockFace('flip');
      await Promise.resolve();
      expect(mount.querySelectorAll('.hd-cface--flip')).toHaveLength(1);
      // From then on a rest builds it in the same task.
      host.exit();
      host.enter({ mode: 'clock', face: 'flip' });
      expect(mount.querySelectorAll('.hd-cface--flip')).toHaveLength(1);
    } finally {
      host.destroy();
      mount.remove();
    }
  });

  it('a face woken from before it lands is not drawn on the next rest’s layer as well', async () => {
    vi.resetModules();
    const fresh = await import('./screensaver.js');
    const mount = document.createElement('div');
    document.body.append(mount);
    const host = new fresh.ScreensaverHost(mount);
    try {
      host.enter({ mode: 'clock', face: 'analog' });
      host.exit();
      await fresh.loadClockFace('analog');
      await Promise.resolve();
      expect(mount.querySelector('.hd-screensaver')).toBeNull();
    } finally {
      host.destroy();
      mount.remove();
    }
  });
});
