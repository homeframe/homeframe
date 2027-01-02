/**
 * The Air quality screen (window-house-sheets.js airSheet): four readings with
 * their values and meanings from the existing air service, a missing reading
 * that says so, and the household notice when there is one.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { setLocale } from '../core/i18n.js';
import { airSheet } from './window-house-sheets.js';

afterEach(() => setLocale('en'));

const AIR = {
  on: true,
  outdoor: { aqi: 162, band: 'unhealthy' },
  pollen: { value: 4, band: 'high', pollen: 'grass' },
  uv: { value: 6.5, band: 'high' },
  indoor: { aqi: 54, band: 'moderate', room: 'Kitchen' },
  notices: [],
};

const sheetText = (data) => airSheet(data).sections[0].textContent;

describe('the Air quality screen', () => {
  it('shows all four groups with value and meaning', () => {
    const sheet = airSheet(AIR);
    expect(sheet.title).toBe('Air quality');
    const text = sheet.sections[0].textContent;
    expect(text).toContain('Outdoor air');
    expect(text).toContain('Unhealthy');
    expect(text).toContain('AQI 162');
    expect(text).toContain('Pollen');
    expect(text).toContain('High');
    expect(text).toContain('UV');
    expect(text).toContain('UV 6.5');
    expect(text).toContain('Indoor air');
    expect(text).toContain('Moderate');
    expect(text).toContain('Kitchen');
  });

  it('uses the household notice words when the air service has one', () => {
    const text = sheetText({
      ...AIR,
      notices: [{ kind: 'outdoor', band: 'unhealthy', aqi: 162 }],
    });
    expect(text).toContain('Air unhealthy, keep windows shut · AQI 162');
    // The other groups keep their band words and values.
    expect(text).toContain('High');
    expect(text).toContain('Kitchen');
  });

  it('says a missing reading right now and still shows the others', () => {
    const text = sheetText({ ...AIR, pollen: null, indoor: null });
    expect(text).toContain('Outdoor air');
    expect(text).toContain('Unhealthy');
    expect(text).toContain('No reading right now');
    expect(text.match(/No reading right now/g)).toHaveLength(2);
    expect(text).toContain('UV');
  });

  it('says a missing reading for every group when the switch is off or all are absent', () => {
    const text = sheetText({ on: false, outdoor: null, pollen: null, uv: null, indoor: null, notices: [] });
    expect(text.match(/No reading right now/g)).toHaveLength(4);
  });

  it('speaks Swedish for the Swedish menu and screen', async () => {
    await setLocale('sv');
    const sheet = airSheet({ ...AIR, outdoor: { aqi: 120, band: 'sensitive' }, pollen: null });
    expect(sheet.title).toBe('Luftkvalitet');
    const text = sheet.sections[0].textContent;
    expect(text).toContain('Luft ute');
    expect(text).toContain('Luft inne');
    expect(text).toContain('Ingen mätning just nu');
    expect(text).toContain('Dålig för känsliga grupper');
  });
});
