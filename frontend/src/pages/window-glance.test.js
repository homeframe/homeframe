// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';

import { installGlance } from './window-glance.js';

// The day's lines on a short glass (#262): an 800 x 480 panel holds one line at
// rest, so what leads matters. Made-up house throughout.
const STORM = [{ event: 'Winter Storm Warning', severity: 'severe', until: new Date(Date.now() + 5 * 3600_000).toISOString() }];
const WATCH = [{ event: 'Frost Advisory', severity: 'minor', until: new Date(Date.now() + 5 * 3600_000).toISOString() }];

function lines({ height, alerts = [], trash = null }) {
  const states = { 'weather.home': { state: 'cloudy', attributes: { temperature: 12, alerts } } };
  const mk = () => document.createElement('div');
  const w = {
    config: { morning: false, weather: 'weather.home' },
    root: { classList: { toggle() {} }, clientHeight: height },
    timeNode: mk(), ampmNode: mk(), dateNode: mk(), linesNode: mk(), hoursNode: mk(), quietNode: mk(),
    live: { states, dashboard: {} }, alerts: [], hourly: [], daily: [], events: [], countdowns: [], trash,
    roomy: () => false, nowPlaying: () => null, changed: () => true,
  };
  installGlance(w);
  w.paintLines(states);
  return [...w.linesNode.children].map((node) => node.textContent);
}

describe('the lines on a short glass lead with what matters', () => {
  const trash = { when: 'today', recycling: false };

  it('a Severe weather alert takes the first line, then trash day, then the usual lead', () => {
    expect(lines({ height: 480, alerts: STORM, trash })[0]).toMatch(/^Winter Storm Warning · Severe/);
    expect(lines({ height: 480, alerts: WATCH, trash })[0]).toBe('Trash day today');
    expect(lines({ height: 480, trash })[0]).toBe('Trash day today');
    expect(lines({ height: 480 })[0]).toBe('12°, cloudy');
  });

  it('a minor alert with nothing else due keeps the usual order', () => {
    expect(lines({ height: 480, alerts: WATCH })).toEqual(['12°, cloudy', expect.stringMatching(/^Frost Advisory/)]);
  });

  it('a tall glass keeps the usual order, weather first', () => {
    expect(lines({ height: 800, alerts: STORM, trash }).slice(0, 2)).toEqual(['12°, cloudy', expect.stringMatching(/^Winter Storm/)]);
    expect(lines({ height: 800, trash }).at(-1)).toBe('Trash day today');
  });
});
