/**
 * ASS/SSA subtitles drawn by libass in the browser (#240).
 *
 * A browser’s own subtitles (WebVTT cues) cannot turn words, draw shapes or
 * use a font the film carries, so the server’s styled WebVTT
 * (backend media/subtitle_ass.py) drops those. Where this screen’s browser
 * can run it, an ASS track is drawn instead by JASSUB (libass built for
 * WebAssembly, in a worker, onto a canvas over the picture): everything
 * libass draws, with the fonts inside the film (Matroska attachments, the
 * server’s `fonts`) and the fonts inside the script (its `[Fonts]` section,
 * `embeddedFonts`).
 *
 * - **Only for an ASS track, only when chosen.** The renderer (about 2 MB of
 *   WebAssembly and its worker) is loaded the first time an ASS track is
 *   shown, never at start-up; SubRip and WebVTT stay the browser’s cues.
 * - **The cues are the fallback.** The track’s styled WebVTT shows while the
 *   script is fetched (a track inside a large film is read out first) and
 *   stays where the renderer cannot start: a browser without WebAssembly,
 *   workers, OffscreenCanvas or `requestVideoFrameCallback` (an old iPad), a
 *   screen with very little memory, a renderer that fails or is not ready in
 *   `READY_MS`. The player (./player.js) hides the cues only once the
 *   renderer is up.
 * - **Nothing leaves the house.** Fonts the film and the script do not carry
 *   are not looked up anywhere (`queryFonts: false`): libass’s own default
 *   font stands in.
 */

/** A renderer not ready in this long is given up on: the cues stay. */
export const READY_MS = 10_000;
/** A screen with less memory than this (GB, where the browser says) keeps the cues. */
const MIN_MEMORY_GB = 1;

/**
 * Whether this browser can run the renderer at all. `scope` is the window
 * (a stand-in in tests).
 */
export function canRenderAss(scope = globalThis) {
  try {
    if (typeof scope.WebAssembly?.instantiate !== 'function') return false;
    if (typeof scope.Worker !== 'function' || typeof scope.OffscreenCanvas !== 'function') return false;
    if (typeof scope.HTMLCanvasElement?.prototype?.transferControlToOffscreen !== 'function') return false;
    // JASSUB’s own polyfill for this is not shipped (vite.config.js): it is native
    // in every browser the renderer runs in (Chrome 83, Safari 15.4, Firefox 132).
    if (typeof scope.HTMLVideoElement?.prototype?.requestVideoFrameCallback !== 'function') return false;
    const memory = Number(scope.navigator?.deviceMemory);
    if (Number.isFinite(memory) && memory > 0 && memory < MIN_MEMORY_GB) return false;
    return true;
  } catch {
    return false;
  }
}

/** ASS’s own encoding of a font’s bytes: six bits a character, from '!'. */
function decodeFontLines(lines) {
  const text = lines.join('');
  const out = [];
  let at = 0;
  for (; at + 4 <= text.length; at += 4) {
    const n = ((text.charCodeAt(at) - 33) << 18) | ((text.charCodeAt(at + 1) - 33) << 12)
      | ((text.charCodeAt(at + 2) - 33) << 6) | (text.charCodeAt(at + 3) - 33);
    out.push((n >> 16) & 0xff, (n >> 8) & 0xff, n & 0xff);
  }
  const rest = text.length - at;
  if (rest === 2) {
    const n = ((text.charCodeAt(at) - 33) << 18) | ((text.charCodeAt(at + 1) - 33) << 12);
    out.push((n >> 16) & 0xff);
  } else if (rest === 3) {
    const n = ((text.charCodeAt(at) - 33) << 18) | ((text.charCodeAt(at + 1) - 33) << 12)
      | ((text.charCodeAt(at + 2) - 33) << 6);
    out.push((n >> 16) & 0xff, (n >> 8) & 0xff);
  }
  return Uint8Array.from(out);
}

/**
 * The fonts a script carries itself, in its `[Fonts]` section: each
 * `fontname:` line names one, and the lines after it are its bytes in ASS’s
 * own encoding (Aegisub writes them so). `{ name, bytes }` each, in order.
 */
export function embeddedFonts(script) {
  const fonts = [];
  let inFonts = false;
  let current = null;
  const close = () => {
    if (current && current.lines.length) {
      const bytes = decodeFontLines(current.lines);
      if (bytes.length) fonts.push({ name: current.name, bytes });
    }
    current = null;
  };
  for (const raw of String(script ?? '').split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith('[')) {
      close();
      inFonts = line.toLowerCase() === '[fonts]';
      continue;
    }
    if (!inFonts || !line) continue;
    const named = /^fontname:\s*(.+)$/i.exec(line);
    if (named) {
      close();
      current = { name: named[1].trim(), lines: [] };
    } else if (current && /^[!-`]+$/.test(line)) {
      current.lines.push(line);
    }
  }
  close();
  return fonts;
}

const loadJassub = () => import('jassub').then((module) => module.default);

function within(ms, promise) {
  let timer = null;
  return Promise.race([
    promise,
    new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('ready-timeout')), ms); }),
  ]).finally(() => clearTimeout(timer));
}

/**
 * Start the renderer for one ASS track over `video`: the script from
 * `scriptUrl`, the film’s fonts from `fontsUrl` (the server’s list). Resolves
 * to a handle with `destroy` once it is drawing, or to null where it cannot
 * start (and the cues stay). `signal` gives up a start nobody wants any more.
 * `load` (the JASSUB class), `fetchFn` and `scope` are the real ones except in
 * tests.
 */
export async function startAssRenderer({
  video, scriptUrl, fontsUrl = null, signal = null,
  load = loadJassub, fetchFn = globalThis.fetch?.bind(globalThis), scope = globalThis,
  readyMs = READY_MS,
}) {
  if (!video || !scriptUrl || !canRenderAss(scope) || typeof fetchFn !== 'function') return null;
  let instance = null;
  try {
    const base = scope.location?.href;
    const absolute = (url) => (base ? new URL(url, base).href : url);
    const [script, listed, Jassub] = await Promise.all([
      fetchFn(absolute(scriptUrl), { credentials: 'same-origin', signal }).then((answer) => {
        if (!answer.ok) throw new Error('no-script');
        return answer.text();
      }),
      fontsUrl
        ? fetchFn(absolute(fontsUrl), { credentials: 'same-origin', signal })
          .then((answer) => (answer.ok ? answer.json() : { fonts: [] }))
          .catch(() => ({ fonts: [] }))
        : { fonts: [] },
      load(),
    ]);
    if (signal?.aborted) return null;
    if (!/\[script info\]/i.test(script.slice(0, 4096))) return null;
    const fonts = [
      ...(Array.isArray(listed?.fonts) ? listed.fonts : [])
        .filter((font) => typeof font?.src === 'string')
        .map((font) => absolute(font.src)),
      ...embeddedFonts(script).map((font) => font.bytes),
    ];
    instance = new Jassub({ video, subContent: script, fonts, queryFonts: false });
    await within(readyMs, instance.ready);
    if (signal?.aborted) throw new Error('unwanted');
    const made = instance;
    return {
      destroy() {
        try { Promise.resolve(made.destroy()).catch(() => {}); } catch { /* gone already */ }
      },
    };
  } catch {
    try { Promise.resolve(instance?.destroy()).catch(() => {}); } catch { /* never started */ }
    return null;
  }
}
