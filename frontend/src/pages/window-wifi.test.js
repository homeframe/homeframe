// @vitest-environment jsdom
import { describe, expect, it, vi } from 'vitest';

import { qrSvg, wifiSheet } from './window-wifi.js';
import { hasWifiCard, setWifiCard } from '../core/wifi-card.js';
import { setFeaturesOff, tileAllowed } from '../core/features.js';

const flush = () => new Promise((r) => setTimeout(r, 0));

describe("the guests' Wi-Fi card", () => {
  it('is there only when hello says so (a screen that shows it, the Wi-Fi set)', () => {
    setWifiCard({ type: 'hello', wifi: true });
    expect(hasWifiCard()).toBe(true);
    setWifiCard({ type: 'hello', access: { profile: 'guest' } });
    expect(hasWifiCard()).toBe(false);
    setWifiCard(undefined);
    expect(hasWifiCard()).toBe(false);
  });

  it('draws the Guest Wi-Fi tile only on a screen that shows the card (#351)', () => {
    setWifiCard({ wifi: false });
    expect(tileAllowed({ kind: 'wifi' })).toBe(false);
    setWifiCard({ wifi: true });
    expect(tileAllowed({ kind: 'wifi' })).toBe(true);
    setFeaturesOff(['guest_wifi']);
    expect(tileAllowed({ kind: 'wifi' })).toBe(false);
    setFeaturesOff(null);
    setWifiCard(undefined);
  });

  it('shows the code and not the password where the server sent none (a Kid or Guest screen)', async () => {
    const wifi = vi.fn(async () => ({ wifi: { ssid: 'Guest', security: 'WPA', words: false, qr: 'WIFI:T:WPA;S:Guest;P:welcome-in;;' } }));
    const sheet = wifiSheet({ live: { api: { wifi } } });
    sheet.start();
    await vi.waitFor(() => expect(sheet.sections[0].querySelector('svg')).not.toBeNull(), { timeout: 5000 });
    const root = sheet.sections[0];
    expect(root.querySelector('svg.hd-wifi__code')).not.toBeNull();
    expect(root.querySelector('.hd-wifi__password')).toBeNull();
    expect(root.textContent).not.toContain('welcome-in');
    expect(root.textContent).toContain('Ask for the password');
  });

  it('draws the code as SVG nodes: a white square and the dark modules', async () => {
    const svg = await qrSvg('WIFI:T:WPA;S:Guest;P:welcome-in;;');
    expect(svg.tagName.toLowerCase()).toBe('svg');
    expect(svg.getAttribute('viewBox')).toMatch(/^0 0 \d+ \d+$/);
    const [back, dark] = svg.children;
    expect(back.getAttribute('fill')).toBe('#fff');
    expect(dark.getAttribute('d').length).toBeGreaterThan(100);
  });

  it('shows the name, the password and the code when opened', async () => {
    const wifi = vi.fn(async () => ({ wifi: { ssid: 'Guest', password: 'welcome-in', security: 'WPA', qr: 'WIFI:T:WPA;S:Guest;P:welcome-in;;' } }));
    const sheet = wifiSheet({ live: { api: { wifi } } });
    sheet.start();
    await vi.waitFor(() => expect(sheet.sections[0].querySelector('svg')).not.toBeNull(), { timeout: 5000 });
    const root = sheet.sections[0];
    expect(root.querySelector('.hd-wifi__name').textContent).toBe('Guest');
    expect(root.querySelector('.hd-wifi__password').textContent).toBe('welcome-in');
    expect(root.querySelector('svg.hd-wifi__code')).not.toBeNull();
  });

  it('says how a laptop joins a hidden network (#370)', async () => {
    const wifi = vi.fn(async () => ({ wifi: { ssid: 'Guest', password: 'welcome-in', security: 'WPA', hidden: true, qr: 'WIFI:T:WPA;S:Guest;P:welcome-in;H:true;;' } }));
    const sheet = wifiSheet({ live: { api: { wifi } } });
    sheet.start();
    await vi.waitFor(() => expect(sheet.sections[0].querySelector('svg')).not.toBeNull(), { timeout: 5000 });
    expect(sheet.sections[0].textContent).toContain('The network is hidden');
  });

  it('says to ask the host when there is no card', async () => {
    const sheet = wifiSheet({ live: { api: { wifi: vi.fn(async () => { throw new Error('404'); }) } } });
    sheet.start();
    await flush();
    await flush();
    expect(sheet.sections[0].textContent).toContain('ask your host');
  });
});
