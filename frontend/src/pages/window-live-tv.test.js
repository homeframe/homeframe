// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { pinClock } from '../../test-clock.js';
import { formatTime } from '../core/format.js';
import { tileValue } from './window-tiles.js';
import { liveGroups, liveTile, liveProgress, liveTargets, liveTvSheet, startLive } from './window-live-tv.js';
import { tileNeedsHouse } from './window-away.js';
import { ANTENNA_CHANNELS, LIVE_CHANNELS, liveChannels, liveTvChannels, liveWatch, withLiveTile } from '../../demo/shim/live.js';

/* The On TV now tile and its sheet (#310): Tunarr's channels, what is on, and
 * putting one on a TV. The channels are the demo house's, made up (demo/shim/live.js). */

beforeEach(() => {
  pinClock('2026-12-22T20:10:00');
});


const live = () => liveChannels(new Date());
const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe('the On TV now tile', () => {
  it('says how many channels there are, or that there are none', () => {
    expect(liveTile(live())).toEqual({ value: '4', unit: ' channels', on: true });
    expect(liveTile({ configured: true, channels: [{}] })).toEqual({ value: '1', unit: ' channel', on: true });
    expect(liveTile({ configured: true, channels: [] })).toEqual({ value: 'No channels' });
    expect(liveTile(null)).toEqual({ value: '—' });
    expect(tileValue({ kind: 'live_tv' }, {}, { liveTv: { tile: { value: '2 channels', on: true } } })).toEqual({ value: '2 channels', on: true });
    expect(tileValue({ kind: 'live_tv' }, {}, {})).toEqual({ value: '—' });
  });

  it('reads the channels on start and every minute, and keeps the last read when one fails', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-22T20:10:00') });
    try {
      let fail = false;
      const channels = vi.fn(async () => {
        if (fail) throw new Error('down');
        return liveChannels(new Date());
      });
      const paintTiles = vi.fn();
      const w = { live: { states: {} }, liveIo: { channels } };
      await startLive(w, paintTiles);
      expect(w.liveTv.tile).toEqual({ value: '4', unit: ' channels', on: true });
      fail = true;
      await vi.advanceTimersByTimeAsync(60_000);
      expect(channels).toHaveBeenCalledTimes(2);
      expect(w.liveTv.tile.value).toBe('4');
      expect(paintTiles).toHaveBeenCalledTimes(2);
      clearInterval(w.liveTimer);
    } finally {
      vi.useRealTimers();
    }
  });

  it('needs Tunarr, not Home Assistant', () => {
    expect(tileNeedsHouse({ kind: 'live_tv' })).toBe(false);
  });
});

describe('the sheet', () => {
  it('a row per channel with what is on now and next', () => {
    const sheet = liveTvSheet(live, {}, { targets: async () => [], now: () => Date.now() });
    sheet.start();
    const text = sheet.sections[0].textContent;
    for (const [name] of LIVE_CHANNELS) expect(text).toContain(name);
    expect(sheet.sections[0].querySelectorAll('.hd-win__row')).toHaveLength(4);
    const first = live().channels[0];
    expect(text).toContain(first.now.title);
    expect(text).toContain(first.next.title);
    // the next one's time on the screen's clock (a start in ms, not seconds)
    expect(text).toContain(`Next at ${formatTime(new Date(first.next.start))}`);
  });

  it('a tap on a channel offers the TVs, and a tap on one puts it on there', async () => {
    const watch = vi.fn(async () => ({ ok: true, steps: [{ step: 'play', ok: true, detail: '' }] }));
    const targets = async () => [
      { name: 'Living room TV', tv_id: 'living-room' },
      { name: 'Kitchen Plex', tv_id: '' },
    ];
    const w = {};
    const sheet = liveTvSheet(live, w, { targets, watch, now: () => Date.now() });
    sheet.start();
    await flush();
    sheet.sections[0].querySelector('.hd-win__row-open').click();
    const chips = [...sheet.sections[0].querySelectorAll('.hd-win__chip')];
    // a Plex client cannot tune a channel: only the Homeframe TV is offered
    expect(chips.map((c) => c.textContent)).toEqual(['Watch on Living room TV']);
    chips[0].click();
    await flush();
    expect(watch).toHaveBeenCalledWith('Living room TV', 'demo-1');
    expect(sheet.sections[1].textContent).toBe('Harbor Lights is on Living room TV.');
    // a new read repaints the open sheet, and closing it lets go
    expect(w.paintLive).toBeTypeOf('function');
    sheet.destroy();
    expect(w.paintLive).toBeNull();
  });

  it('says why when the TV did not take it', async () => {
    const watch = async () => ({ ok: false, steps: [{ step: 'wait', ok: false, detail: 'The TV app never connected (after 25s)' }] });
    const sheet = liveTvSheet(live, {}, { targets: async () => [{ name: 'Den TV', tv_id: 'den' }], watch, now: () => Date.now() });
    sheet.start();
    await flush();
    sheet.sections[0].querySelector('.hd-win__row-open').click();
    sheet.sections[0].querySelector('.hd-win__chip').click();
    await flush();
    expect(sheet.sections[1].textContent).toBe('The TV app never connected (after 25s)');
  });

  it('how far in, and only the TVs that run the app', () => {
    expect(liveProgress({ start: 0, stop: 100 }, 25)).toBe(0.25);
    expect(liveProgress({ start: 0, stop: 100 }, 500)).toBe(1);
    expect(liveProgress(null, 5)).toBe(0);
    expect(liveTargets([{ name: 'A', tv_id: 'a' }, { name: 'B' }, null])).toEqual([{ name: 'A', tv_id: 'a' }]);
  });
});

describe('both sources (#314)', () => {
  const both = () => liveTvChannels(new Date());

  it('counts the antenna and the house channels together', () => {
    expect(liveTile(both())).toEqual({ value: '7', unit: ' channels', on: true });
    expect(liveGroups(both()).map((g) => g.id)).toEqual(['antenna', 'tunarr']);
    // a read of Tunarr alone is one group
    expect(liveGroups(live()).map((g) => g.channels.length)).toEqual([4]);
    expect(liveTile({ configured: true, groups: [{ id: 'antenna', channels: [{}, {}] }] }).value).toBe('2');
  });

  it('the sheet names each group, the antenna first, and puts an antenna channel on a TV', async () => {
    const watch = vi.fn(async () => ({ ok: true, steps: [] }));
    const sheet = liveTvSheet(both, {}, { targets: async () => [{ name: 'Den TV', tv_id: 'den' }], watch, now: () => Date.now() });
    sheet.start();
    await flush();
    const labels = [...sheet.sections[0].querySelectorAll('.hd-win__label')].map((n) => n.textContent);
    expect(labels).toEqual(['Antenna', 'Your channels']);
    const text = sheet.sections[0].textContent;
    expect(text.indexOf(ANTENNA_CHANNELS[0][1])).toBeLessThan(text.indexOf(LIVE_CHANNELS[0][0]));
    expect(text).toContain(`${ANTENNA_CHANNELS[0][0]} · ${ANTENNA_CHANNELS[0][1]}`);
    sheet.sections[0].querySelector('.hd-win__row-open').click();
    sheet.sections[0].querySelector('.hd-win__chip').click();
    await flush();
    expect(watch).toHaveBeenCalledWith('Den TV', 'antenna:2.1');
    expect(liveWatch({ target: 'Den TV', channel: 'antenna:2.1' }, new Date()).body.ok).toBe(true);
  });

  it('one source has no group names; an antenna channel with no guide says its network', () => {
    const one = { configured: true, groups: [{ id: 'antenna', channels: [{ id: 'antenna:7.1', number: '7.1', name: 'KCCC', source: 'antenna', affiliate: 'CBS', now: null, next: null }] }] };
    const sheet = liveTvSheet(() => one, {}, { targets: async () => [], now: () => Date.now() });
    sheet.start();
    expect(sheet.sections[0].querySelectorAll('.hd-win__label')).toHaveLength(0);
    expect(sheet.sections[0].textContent).toContain('CBS');
    expect(sheet.sections[0].textContent).not.toContain('Nothing on');
  });
});

describe('the demo house', () => {
  it('always has something on now and next, on the visitor’s clock', () => {
    const now = Date.now();
    for (const channel of live().channels) {
      expect(channel.now.start).toBeLessThanOrEqual(now);
      expect(channel.now.stop).toBeGreaterThan(now);
      expect(channel.next.start).toBe(channel.now.stop);
    }
  });

  it('puts the tile on the living room’s board once, and answers a watch', () => {
    const board = { id: 'livingroom-window', pages: [{ widgets: [{ type: 'window', config: { tiles: [{ kind: 'light' }] } }] }] };
    withLiveTile(withLiveTile(board));
    expect(board.pages[0].widgets[0].config.tiles.map((t) => t.kind)).toEqual(['light', 'live_tv']);
    const other = { id: 'kitchen-window', pages: [{ widgets: [{ type: 'window', config: { tiles: [] } }] }] };
    expect(withLiveTile(other).pages[0].widgets[0].config.tiles).toEqual([]);
    expect(liveWatch({ target: 'Living room TV', channel: 'demo-2' }, new Date()).body.ok).toBe(true);
    expect(liveWatch({ target: 'Living room TV', channel: 'nope' }, new Date()).status).toBe(404);
  });
});
