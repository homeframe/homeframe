/* The wall player and the ASS renderer (#240, ./ass-render.js): an ASS track
 * is drawn by the renderer once it is up, its cues shown until then and
 * wherever it cannot start; any other track is the browser's cues. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const renderers = [];
vi.mock('./ass-render.js', () => ({
  startAssRenderer: vi.fn((options) => {
    let settle;
    const started = new Promise((resolve) => { settle = resolve; });
    const entry = { options, settle, destroy: vi.fn() };
    renderers.push(entry);
    return started;
  }),
}));

const { openPlayer } = await import('./player.js');

const PLEX = {
  kind: 'plex', ticket: 'tick', title: 'A Film', src: '/api/media/here/tick/file', hls: false,
  fallback: '/api/media/here/tick/hls/start.m3u8', poster: null, duration_ms: 5_400_000, resume_ms: 0,
  fonts: '/api/media/here/tick/fonts',
};
const SUBS = [
  { id: '11', kind: 'text', src: '/api/media/here/tick/subtitles/11.vtt', label: 'English', lang: 'en', on: false },
  { id: '12', kind: 'text', src: '/api/media/here/tick/subtitles/12.vtt', label: 'Signs', lang: 'en', on: false,
    script: '/api/media/here/tick/subtitles/12.ass' },
];

let api;
let player;
const modes = () => [...player.node.querySelectorAll('track')].map((track) => track.dataset.mode);
const cc = () => player.node.querySelector('.hd-watch__btn--cc');
const pick = (at) => { cc().click(); [...player.node.querySelectorAll('.hd-watch__choice')][at].click(); };

beforeEach(() => {
  renderers.length = 0;
  api = {
    mediaHereState: vi.fn(() => Promise.resolve({ ok: true })),
    mediaHereSubtitles: vi.fn(() => Promise.resolve({ src: PLEX.src, hls: false, fallback: PLEX.fallback, restart: false })),
  };
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(() => Promise.resolve());
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, 'canPlayType').mockImplementation(() => 'maybe');
});

afterEach(() => {
  player?.close({ quiet: true });
  player = null;
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

describe('an ASS track', () => {
  it('shows its cues until the renderer is up, then the renderer draws it', async () => {
    player = openPlayer({ ...PLEX, subtitles: SUBS }, { api });
    pick(2);
    expect(renderers).toHaveLength(1);
    const [made] = renderers;
    expect(made.options.scriptUrl).toBe(SUBS[1].script);
    expect(made.options.fontsUrl).toBe(PLEX.fonts);
    expect(made.options.video).toBe(player.node.querySelector('video'));
    expect(modes()).toEqual(['disabled', 'showing']);
    made.settle({ destroy: made.destroy });
    await Promise.resolve();
    await Promise.resolve();
    // Drawn by the renderer: its cues away, so nothing is drawn twice.
    expect(modes()).toEqual(['disabled', 'disabled']);
    // Another track: the renderer goes, that track's cues show.
    pick(1);
    expect(made.destroy).toHaveBeenCalled();
    expect(modes()).toEqual(['showing', 'disabled']);
    expect(renderers).toHaveLength(1);
  });

  it('keeps its cues where the renderer cannot start, and does not try again', async () => {
    player = openPlayer({ ...PLEX, subtitles: SUBS }, { api });
    pick(2);
    renderers[0].settle(null);
    await Promise.resolve();
    await Promise.resolve();
    expect(modes()).toEqual(['disabled', 'showing']);
    pick(0);
    pick(2);
    expect(renderers).toHaveLength(1);
    expect(modes()).toEqual(['disabled', 'showing']);
  });

  it('is put away when the player closes', async () => {
    player = openPlayer({ ...PLEX, subtitles: [{ ...SUBS[1], on: true }] }, { api });
    await Promise.resolve();
    expect(renderers).toHaveLength(1);
    renderers[0].settle({ destroy: renderers[0].destroy });
    await Promise.resolve();
    await Promise.resolve();
    player.close({ quiet: true });
    player = null;
    expect(renderers[0].destroy).toHaveBeenCalled();
  });

  it('is never started for a track that is not ASS', () => {
    player = openPlayer({ ...PLEX, subtitles: SUBS }, { api });
    pick(1);
    expect(renderers).toHaveLength(0);
    expect(modes()).toEqual(['showing', 'disabled']);
  });
});
