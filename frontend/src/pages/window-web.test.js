// @vitest-environment jsdom
// A web page on the board itself (#398, pages/window-web.js): a custom link
// shown as a tile or as a page of the board, in a sandboxed frame that runs
// only while it is seen, with a calm card until it loads and an honest one
// when the site refuses to be shown here or never answers.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setResting } from '../core/rest.js';
import { LINK_SANDBOX } from './window-link.js';
import { WEB_ALLOW, WEB_LOAD_MS, WEB_SWAP_MS, installWebPages, webTile, webView } from './window-web.js';

const LINK = { id: 'radar', label: 'Radar', url: 'https://radar.example.com/loop', icon: 'link', show: 'tile', refresh: 0 };
const flush = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); };
const board = (frames = true) => ({
  live: { api: { linkFraming: vi.fn(async () => ({ frames })) }, dashboard: { id: 'kitchen' } },
});
const loaded = (frame) => frame.dispatchEvent(new Event('load'));

describe('a web page on the board', () => {
  let host;
  beforeEach(() => {
    document.body.replaceChildren();
    host = document.createElement('div');
    document.body.append(host);
    setResting(false);
  });
  afterEach(() => {
    vi.useRealTimers();
    setResting(false);
    document.body.replaceChildren();
  });

  it('says it is opening, then fades the page in once it has loaded, in a sandbox with none of the screen\'s devices', async () => {
    const w = board(true);
    const view = webView(w, LINK, host, { seen: () => true });
    expect(host.querySelector('.hd-web__note').textContent).toBeTruthy();
    await flush();
    expect(w.live.api.linkFraming).toHaveBeenCalledWith('kitchen', 'radar', window.location.origin);
    const frame = host.querySelector('iframe.hd-web__frame');
    expect(frame.getAttribute('src')).toBe(LINK.url);
    expect(frame.getAttribute('sandbox')).toBe(LINK_SANDBOX);
    expect(frame.getAttribute('referrerpolicy')).toBe('no-referrer');
    expect(frame.getAttribute('allow')).toBe(WEB_ALLOW);
    for (const device of ['camera', 'microphone', 'geolocation', 'autoplay', 'fullscreen']) {
      expect(WEB_ALLOW).toContain(`${device} 'none'`);
    }
    // Unseen until it has loaded: the calm card stays under it.
    expect(frame.classList.contains('is-in')).toBe(false);
    expect(host.querySelector('.hd-web__note')).not.toBeNull();
    loaded(frame);
    expect(frame.classList.contains('is-in')).toBe(true);
    expect(host.querySelector('.hd-web__note')).toBeNull();
    view.destroy();
    expect(host.querySelector('iframe')).toBeNull();
  });

  it('never frames a site that refuses it: says so, with its address on a page of the board', async () => {
    const view = webView(board(false), LINK, host, { seen: () => true, full: true });
    await flush();
    expect(host.querySelector('iframe')).toBeNull();
    expect(host.classList.contains('is-refused')).toBe(true);
    expect(host.textContent).toContain("This page can't be shown here");
    expect(host.querySelector('.hd-web__address').textContent).toBe(LINK.url);
    view.destroy();
  });

  it('never frames an address that is not a web page', async () => {
    const w = board(true);
    const view = webView(w, { ...LINK, url: 'javascript:alert(1)' }, host, { seen: () => true });
    await flush();
    expect(host.querySelector('iframe')).toBeNull();
    expect(w.live.api.linkFraming).not.toHaveBeenCalled();
    view.destroy();
  });

  it('lets the site go while it is off the glass or the screen rests, and loads it again after', async () => {
    let seen = true;
    const view = webView(board(true), LINK, host, { seen: () => seen });
    await flush();
    loaded(host.querySelector('iframe'));
    seen = false;
    view.sync();
    expect(host.querySelector('iframe')).toBeNull();
    expect(host.querySelector('.hd-web__note')).not.toBeNull();
    seen = true;
    view.sync();
    const again = host.querySelector('iframe');
    expect(again).not.toBeNull();
    loaded(again);
    setResting(true);
    expect(host.querySelector('iframe')).toBeNull();
    setResting(false);
    expect(host.querySelector('iframe')).not.toBeNull();
    view.destroy();
  });

  it('loads it again on its refresh behind the page shown, and swaps them only once it is in', async () => {
    vi.useFakeTimers();
    const view = webView(board(true), { ...LINK, refresh: 5 }, host, { seen: () => true });
    await flush();
    const first = host.querySelector('iframe');
    loaded(first);
    vi.advanceTimersByTime(5 * 60_000);
    const frames = host.querySelectorAll('iframe');
    expect(frames).toHaveLength(2);
    // The page shown stays in front until the new one has loaded: no blink.
    expect(first.isConnected).toBe(true);
    loaded(frames[1]);
    expect(frames[1].classList.contains('is-in')).toBe(true);
    // Faded in over the old one, which goes only after.
    expect(first.isConnected).toBe(true);
    vi.advanceTimersByTime(WEB_SWAP_MS);
    expect(first.isConnected).toBe(false);
    expect(host.querySelectorAll('iframe')).toHaveLength(1);
    expect(frames[1].classList.contains('is-in')).toBe(true);
    view.destroy();
  });

  it('says honestly when the page never answers', async () => {
    vi.useFakeTimers();
    const view = webView(board(null), LINK, host, { seen: () => true });
    await flush();
    expect(host.querySelector('iframe')).not.toBeNull();
    vi.advanceTimersByTime(WEB_LOAD_MS + 10);
    expect(host.querySelector('.hd-web__note').textContent).toMatch(/isn't answering/);
    view.destroy();
  });

  it('as a tile, runs the page only while its card is on the glass and shown', async () => {
    const node = document.createElement('div');
    const body = document.createElement('div');
    node.append(body);
    document.body.append(node);
    const made = { tile: { kind: 'web', link: 'radar', web: LINK }, node, body };
    const tile = webTile(made, board(true));
    await flush();
    expect(body.querySelector('iframe')).not.toBeNull();
    node.hidden = true;
    tile.paint();
    await new Promise((resolve) => setTimeout(resolve, 40));
    expect(body.querySelector('iframe')).toBeNull();
    tile.destroy();
  });

  it('as a page of the board, fills the glass in place of the tiles while it is the page shown', async () => {
    const root = document.createElement('div');
    const top = document.createElement('div');
    top.className = 'hd-win__top';
    const glance = document.createElement('div');
    glance.className = 'hd-win__glance';
    top.append(glance);
    const tilesNode = document.createElement('div');
    root.append(top, tilesNode);
    document.body.append(root);
    const w = { ...board(true), root, tilesNode, section: 0 };
    const sections = [{ name: 'Home', pages: [[]] }, { name: 'Radar', web: LINK, pages: [[]] }];
    installWebPages(w, sections);
    await flush();
    const box = root.querySelector('.hd-win__web');
    expect(box.hidden).toBe(true);
    expect(root.classList.contains('is-web-page')).toBe(false);
    expect(box.querySelector('iframe')).toBeNull();
    w.section = 1;
    w.paintWeb();
    await flush();
    expect(box.hidden).toBe(false);
    expect(root.classList.contains('is-web-page')).toBe(true);
    expect(box.getAttribute('aria-label')).toBe('Radar');
    expect(box.querySelector('iframe')).not.toBeNull();
    // The clock and the tiles stand aside; the band (its pills and menu) stays.
    expect([glance.style.display, tilesNode.style.display, top.style.display]).toEqual(['none', 'none', '']);
    w.section = 0;
    w.paintWeb();
    expect(box.querySelector('iframe')).toBeNull();
    expect([glance.style.display, tilesNode.style.display]).toEqual(['', '']);
    w.stopWeb();
    expect(root.querySelector('.hd-win__web')).toBeNull();
  });
});
