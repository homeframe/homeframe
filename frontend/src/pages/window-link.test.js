// @vitest-environment jsdom
// A custom link opened (#339, pages/window-link.js): the page full screen in a
// sandboxed frame, or a plain message when the page refuses to be shown here.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _resetLayers } from '../core/layer.js';
import { _resetSurfaceManager } from '../core/surface-manager.js';
import { closeAllDetails, isDetailOpen } from '../detail/screen.js';
import { LINK_SANDBOX, openLink } from './window-link.js';

const LINK = { id: 'darts', label: 'Darts', url: 'http://homeassistant.local:8123/dartnest', icon: 'link' };
const flush = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); };
const board = (linkFraming) => ({ live: { api: { linkFraming }, dashboard: { id: 'kitchen' } } });

describe('a custom link, opened', () => {
  beforeEach(() => {
    _resetSurfaceManager();
    _resetLayers();
    document.body.replaceChildren();
  });
  afterEach(() => {
    closeAllDetails();
    document.body.replaceChildren();
  });

  it('shows the page in a frame that may run an app but not leave the screen', async () => {
    const linkFraming = vi.fn(async () => ({ frames: true }));
    const screen = await openLink(board(linkFraming), LINK);
    expect(linkFraming).toHaveBeenCalledWith('kitchen', 'darts', window.location.origin);
    const frame = screen.root.querySelector('iframe.hd-link__frame');
    expect(frame.getAttribute('src')).toBe(LINK.url);
    const allowed = frame.getAttribute('sandbox').split(' ');
    expect(allowed).toEqual(expect.arrayContaining(['allow-scripts', 'allow-same-origin', 'allow-forms']));
    for (const never of ['allow-top-navigation', 'allow-popups', 'allow-downloads', 'allow-pointer-lock']) {
      expect(LINK_SANDBOX).not.toContain(never);
    }
    expect(frame.getAttribute('referrerpolicy')).toBe('no-referrer');
    expect(frame.hasAttribute('allow')).toBe(false);
    expect(frame.getAttribute('title')).toContain('Darts');
    // The way out: the corner close and Back, both on the screen, the focus on Back.
    expect(screen.root.querySelector('.hd-detail__close')).not.toBeNull();
    expect(document.activeElement).toBe(screen.root.querySelector('.hd-detail__back'));
    expect(screen.root.classList.contains('hd-detail--link')).toBe(true);
    // Used with the hands: the screen stays awake under it.
    expect(screen.root.querySelector('[data-hd-awake]')).not.toBeNull();
  });

  it('shows the frame when the server cannot tell, or does not answer', async () => {
    const unsure = await openLink(board(async () => ({ frames: null })), LINK);
    expect(unsure.root.querySelector('iframe')).not.toBeNull();
    closeAllDetails();
    const failing = await openLink(board(async () => { throw new Error('offline'); }), LINK);
    expect(failing.root.querySelector('iframe')).not.toBeNull();
  });

  it('does not show the frame when the framing route answers 404', async () => {
    const linkFraming = vi.fn(async () => {
      throw Object.assign(new Error('No such link'), { status: 404 });
    });
    const screen = await openLink(board(linkFraming), LINK);
    expect(screen.root.querySelector('iframe')).toBeNull();
    expect(screen.root.querySelector('.hd-link__refused')).not.toBeNull();
  });

  it('says a page that refuses cannot be shown, with its address, and no frame', async () => {
    const screen = await openLink(board(async () => ({ frames: false })), LINK);
    expect(screen.root.querySelector('iframe')).toBeNull();
    const said = screen.root.querySelector('.hd-link__refused');
    expect(said.textContent).toContain("This page can't be shown here");
    expect(said.querySelector('.hd-link__address').textContent).toBe(LINK.url);
  });

  it('closes with Escape, Back or the corner close', async () => {
    let screen = await openLink(board(async () => ({ frames: true })), LINK);
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(isDetailOpen()).toBe(false);
    screen = await openLink(board(async () => ({ frames: true })), LINK);
    screen.root.querySelector('.hd-detail__close').click();
    expect(isDetailOpen()).toBe(false);
    screen = await openLink(board(async () => ({ frames: true })), LINK);
    screen.root.querySelector('.hd-detail__back').click();
    expect(isDetailOpen()).toBe(false);
  });

  it('draws nothing more when it was closed before the server answered', async () => {
    let answer;
    const pending = openLink(board(() => new Promise((resolve) => { answer = resolve; })), LINK);
    await flush();
    closeAllDetails();
    answer({ frames: true });
    const screen = await pending;
    expect(screen.root.querySelector('iframe')).toBeNull();
  });

  it('checks an open tile\'s page by its address, and says when it refuses', async () => {
    const linkFraming = vi.fn(async () => ({ allowed: true, frames: false }));
    const tileLink = { label: 'Weather', url: 'https://weather.example/dashboard' };
    const screen = await openLink(board(linkFraming), tileLink);
    expect(linkFraming).toHaveBeenCalledWith('kitchen', null, window.location.origin, tileLink.url);
    expect(screen.root.querySelector('iframe')).toBeNull();
    const said = screen.root.querySelector('.hd-link__refused');
    expect(said.textContent).toContain("This page can't be shown here");
    expect(said.querySelector('.hd-link__address').textContent).toBe(tileLink.url);
  });

  it('opens an allowed tile page in the frame', async () => {
    const linkFraming = vi.fn(async () => ({ allowed: true, frames: true }));
    const tileLink = { label: 'Weather', url: 'https://weather.example/dashboard' };
    const screen = await openLink(board(linkFraming), tileLink);
    expect(linkFraming).toHaveBeenCalledWith('kitchen', null, window.location.origin, tileLink.url);
    const frame = screen.root.querySelector('iframe.hd-link__frame');
    expect(frame.getAttribute('src')).toBe(tileLink.url);
    expect(frame.getAttribute('title')).toContain('Weather');
    screen.root.querySelector('.hd-detail__back').click();
    expect(isDetailOpen()).toBe(false);
  });

  it('does not open a tile page the address list refuses, and leaves a note on the board', async () => {
    const linkFraming = vi.fn(async () => ({ allowed: false }));
    const showNote = vi.fn();
    const w = { ...board(linkFraming), showNote };
    const tileLink = { label: 'Weather', url: 'https://weather.example/dashboard' };
    expect(await openLink(w, tileLink)).toBeNull();
    expect(linkFraming).toHaveBeenCalledWith('kitchen', null, window.location.origin, tileLink.url);
    expect(showNote).toHaveBeenCalledWith("This page can't be opened here", 'info');
    expect(isDetailOpen()).toBe(false);
    expect(document.querySelector('iframe')).toBeNull();
  });

  it('says a tile page did not load when it is allowed but does not answer, with Back', async () => {
    const linkFraming = vi.fn(async () => ({ allowed: true, frames: null }));
    const tileLink = { label: 'Weather', url: 'https://weather.example/dashboard' };
    const screen = await openLink(board(linkFraming), tileLink);
    expect(screen.root.querySelector('iframe')).toBeNull();
    const said = screen.root.querySelector('.hd-link__failed');
    expect(said).not.toBeNull();
    expect(said.textContent).toContain('This page did not load');
    expect(said.querySelector('.hd-link__address').textContent).toBe(tileLink.url);
    const back = screen.root.querySelector('.hd-detail__back');
    expect(back).not.toBeNull();
    back.click();
    expect(isDetailOpen()).toBe(false);
  });

  it('gates a board link opened from a tile, asks with the tile flag, and names the tile', async () => {
    const linkFraming = vi.fn(async () => ({ allowed: true, frames: true }));
    const screen = await openLink(board(linkFraming), LINK, { fromTile: true, title: 'Weather tile' });
    expect(linkFraming).toHaveBeenCalledWith('kitchen', 'darts', window.location.origin, undefined, true);
    const frame = screen.root.querySelector('iframe.hd-link__frame');
    expect(frame.getAttribute('src')).toBe(LINK.url);
    expect(frame.getAttribute('title')).toContain('Weather tile');
    closeAllDetails();
    const showNote = vi.fn();
    const w = { ...board(async () => ({ allowed: false })), showNote };
    expect(await openLink(w, LINK, { fromTile: true, title: 'Weather tile' })).toBeNull();
    expect(showNote).toHaveBeenCalledWith("This page can't be opened here", 'info');
    expect(isDetailOpen()).toBe(false);
  });

  it('never opens an address that is not a web page', async () => {
    const linkFraming = vi.fn();
    expect(await openLink(board(linkFraming), { ...LINK, url: 'javascript:alert(1)' })).toBeNull();
    expect(linkFraming).not.toHaveBeenCalled();
    expect(isDetailOpen()).toBe(false);
  });
});

describe('custom links in the house menu', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-29T12:00:00'));
    _resetSurfaceManager();
    _resetLayers();
    document.body.replaceChildren();
  });
  afterEach(() => {
    closeAllDetails();
    vi.useRealTimers();
    document.body.replaceChildren();
  });

  async function openMenu(dashboard) {
    const { default: widget } = await import('./window.js');
    const linkFraming = vi.fn(async () => ({ frames: true }));
    const root = widget.render({ states: {}, config: { tiles: [] }, callService: () => {}, dashboard, api: { linkFraming } });
    document.body.append(root);
    root.querySelector('.hd-win__more').click();
    vi.advanceTimersByTime(1000);
    return { root, linkFraming };
  }

  it('lists the board\'s links last, and a press opens the page', async () => {
    const { root, linkFraming } = await openMenu({ id: 'kitchen', links: [LINK, { id: 'x', label: 'Bad', url: 'data:text/html,x' }] });
    const entries = [...document.querySelectorAll('[data-entry]')].map((node) => node.dataset.entry);
    expect(entries).toContain('link-darts');
    expect(entries).not.toContain('link-x');
    const chip = document.querySelector('[data-entry="link-darts"]');
    expect(chip.textContent).toContain('Darts');
    chip.click();
    vi.useRealTimers();
    for (let i = 0; i < 50 && !document.querySelector('iframe.hd-link__frame'); i += 1) await new Promise((r) => setTimeout(r, 5));
    expect(linkFraming).toHaveBeenCalled();
    expect(document.querySelector('iframe.hd-link__frame').getAttribute('src')).toBe(LINK.url);
    root._destroy?.();
  });

  it('has no link entries on a board without links', async () => {
    const { root } = await openMenu({ id: 'kitchen' });
    expect(document.querySelector('[data-entry^="link-"]')).toBeNull();
    root._destroy?.();
  });
});
