/**
 * The camera sheet (window-sheets.js): a camera live, in the sheet, with the
 * house's other cameras a tap away.
 *
 * In the start-up bundle while the window's other sheets load on demand
 * (#321): the doorbell and the attention card open it, and a ring must be
 * on the glass at once, never behind a fetch.
 */

import { refreshGlass } from '../core/glass.js';
import { afterDrawn } from '../core/layer.js';
import { decodeWithin } from '../core/picture-bg.js';
import { el } from '../core/dom.js';
import { chip, chips } from './window-parts.js';
import { getIntercom } from '../core/intercom.js';


/** Has this camera node painted a picture (its poster, or video playing)? */
function hasPicture(node) {
  const still = node.querySelector('.hd-camera__still');
  if (still?.complete && still.naturalWidth > 0 && still.getAttribute('src')) return true;
  const video = node.querySelector('video');
  return Boolean(video && video.readyState >= 2 && !video.paused);
}

/** The width / height of the picture a camera node has painted, or null while there is none (#250). */
function pictureShape(node) {
  const still = node.querySelector('.hd-camera__still');
  if (still?.complete && still.naturalWidth > 0 && still.naturalHeight > 0 && still.getAttribute('src')) {
    return still.naturalWidth / still.naturalHeight;
  }
  const video = node.querySelector('video');
  return video && video.videoWidth > 0 && video.videoHeight > 0 ? video.videoWidth / video.videoHeight : null;
}

/** The widest shape the sheet's box has: 16:9, as it always was. A wider stream keeps bars above and below. */
const WIDEST_SHAPE = 16 / 9;

/**
 * The poster drawn whole or not at all (UI-STANDARDS MOT-9). One ready as its
 * `src` was set (a still in the page's memory cache) is drawn in this frame,
 * as the sheet always did. One still loading stays clear (motion.css
 * `hd-decoding`) until this element has decoded it: a held still is an object
 * URL, which the browser reads asynchronously, and on a busy host it was not
 * there for the sheet's first frames and popped in under the switched-to
 * camera's live layer (uiqa crawl IMG-POP, livingtab@stage "Front door#1 >
 * Back yard", only under host load, 2026-11-30). A picture that fails is let
 * go clear (a broken <img> with no alt draws nothing).
 */
export function posterWhenDecoded(img) {
  if ((img.complete && img.naturalWidth > 0) || typeof img.decode !== 'function') return img;
  img.classList.add('hd-decoding');
  const shown = () => img.classList.remove('hd-decoding');
  decodeWithin(img).then(shown, shown);
  return img;
}

/** How long a camera's live picture must have been up before the snapshot behind it goes. */
const LIVE_SETTLE_MS = 500;

/**
 * Switching cameras never shows black: the picture on screen stays on top
 * until the next camera has painted its first frame (poster or video), then
 * fades out over it. Measured on the kitchen wall: a bare swap was half a
 * second of black and "Connecting…". The first open starts from the snapshot
 * the tile already holds (same URL, so it comes from the browser's cache).
 *
 * `liveAfterFrame`: the first camera's live layer (the camera widget, its
 * player and its observers) is built once the sheet's first frame is drawn,
 * not in the tap's task. The sheet rises on the poster, which is the same
 * picture; built in the tap, the widget was a sixth of the long task the crawl
 * measured on a camera's first open on a phone (issue 114).
 */
export function cameraSheet(live, camera, cameras = [], renderCamera, posterFor = null, { liveAfterFrame = false, talk = false } = {}) {
  const holder = el('div', { class: 'hd-win__camera' });
  // Talk (issue 135), from its own code, fetched when the sheet may use it.
  let talker = null;
  const talkTo = (name) => {
    talker ??= import('../runtime/camera-talk.js').then((m) => m.addTalk(holder, live));
    talker.then((m) => m.show(name)).catch(() => {});
  };
  const titleOf = (name) => cameras.find((c) => c.camera === name)?.label ?? name.replace(/^camera\./, '').replace(/_/g, ' ');
  let current = null;
  let waiting = 0;
  const built = { title: titleOf(camera), icon: 'camera', kind: 'camera', wide: true, setTitle: null };
  // On a small glass the chips are one row that scrolls sideways (#245): the
  // chosen camera's chip is brought to the middle of it. Only that row moves,
  // and only when it has more chips than room.
  const showChosen = () => {
    const chosen = switcher.querySelector('.hd-win__chip.is-solid');
    if (!chosen || switcher.scrollWidth <= switcher.clientWidth + 1) { markMore(); return; }
    const row = switcher.getBoundingClientRect();
    const at = chosen.getBoundingClientRect();
    switcher.scrollLeft += at.left - row.left - (row.width - at.width) / 2;
    markMore();
  };
  // A row that scrolls says so (#250): `has-more-left` / `has-more-right` (the
  // glass's own sides, whichever way the text runs) while chips are out of
  // sight on that side; the stylesheet fades that edge. Neither when it fits.
  const markMore = () => {
    const room = switcher.scrollWidth - switcher.clientWidth;
    const fits = room <= 1;
    const rtl = !fits && getComputedStyle(switcher).direction === 'rtl';
    const at = rtl ? -switcher.scrollLeft : switcher.scrollLeft; // distance from the row's start
    const startSide = rtl ? 'right' : 'left';
    const endSide = rtl ? 'left' : 'right';
    switcher.classList.toggle(`has-more-${startSide}`, !fits && at > 2);
    switcher.classList.toggle(`has-more-${endSide}`, !fits && at < room - 2);
  };
  const mount = (name, { later = false } = {}) => {
    const leaving = current;
    // The camera that was showing goes at once, showing the new one's snapshot:
    // left on top until the new stream drew (up to 4 s), it was the front door
    // under the title "Patio" (uicrawl, 2026-10-29).
    if (leaving) {
      current = null;
      leaving.classList.add('is-leaving');
      // Torn down once: by this, or by the sheet's destroy if it closes first.
      leaving._leaveTimer = setTimeout(() => { leaving.remove(); refreshGlass(); leaving._destroy?.(); leaving._destroy = null; }, 260);
      holder.classList.remove('is-live');
    }
    built.setTitle?.(titleOf(name));
    switcher.querySelectorAll('.hd-win__chip').forEach((c) => c.classList.toggle('is-solid', c.dataset.camera === name));
    showChosen();
    // Behind every layer, the newest snapshot this panel already holds, as an
    // <img> decoded in the frame that shows it: a CSS background decodes
    // afterwards, so the sheet's first frame was a black box (wallcheck,
    // 2026-10-28). The tile shows the same URL, so it is already in the cache.
    const snap = posterFor?.(name) ?? live.frigate?.snapshotUrl?.(name);
    if (snap) {
      const poster = el('img', { class: 'hd-win__camera-poster', attrs: { alt: '', decoding: 'sync', src: snap } });
      holder.querySelector('.hd-win__camera-poster')?.remove();
      holder.appendChild(poster);
      posterWhenDecoded(poster);
    }
    const token = ++waiting;
    const layer = () => {
      // Switched or closed before it was built: nothing to build.
      if (token !== waiting) return;
      const next = renderCamera(name, snap);
      next.classList.add('hd-win__camera-layer');
      // The first camera's chip: the sheet was not on the glass when it was chosen.
      showChosen();
      holder.insertBefore(next, holder.firstChild);
      current = next;
      // Talking back: through Frigate's go2rtc, or Home Assistant's WebRTC for
      // a camera Home Assistant says takes sound (runtime/camera-talk.js).
      if (talk && getIntercom().canCall) talkTo(name);
      const started = performance.now();
      let seen = 0;
      const check = () => {
        if (token !== waiting) return;
        const now = performance.now();
        const has = hasPicture(next);
        seen = has ? (seen || now) : 0;
        // The box takes the stream's real shape once a frame says it (a 4:3 camera
        // is not barred at its sides); until then 16:9, so nothing moves under it.
        const shape = has ? pictureShape(next) : null;
        if (shape) {
          const ratio = Math.min(WIDEST_SHAPE, Math.max(0.5, shape));
          if (Math.abs(ratio - (Number(holder.dataset.shape) || WIDEST_SHAPE)) > 0.01) {
            holder.dataset.shape = String(ratio);
            holder.style.setProperty('--hd-cam-ratio', ratio.toFixed(4));
          }
        }
        // Settled: the layer's picture has been there half a second. "Loaded" is not
        // "painted": removing the snapshot the moment the image reported complete
        // showed one black frame on the Pi before the picture drew (2026-10-28).
        // The snapshot is behind the layer, so keeping it a little longer is free.
        if (!(has && now - seen >= LIVE_SETTLE_MS) && now - started < 4000) {
          requestAnimationFrame(check);
          return;
        }
        // The layer has its own picture: the snapshot behind it goes. Left there,
        // a live picture fitted inside the box showed the snapshot's edges round
        // it — two pictures, one frozen (the desk, 2026-10-28).
        if (has) {
          holder.querySelector('.hd-win__camera-poster')?.remove();
          holder.classList.add('is-live');
        }
      };
      requestAnimationFrame(check);
    };
    if (later) afterDrawn(layer);
    else layer();
  };
  const switcher = chips(cameras.map((c) => {
    const b = chip(c.label ?? c.camera, () => { if (current?.dataset.camera !== c.camera) mount(c.camera); });
    b.dataset.camera = c.camera;
    return b;
  }));
  switcher.addEventListener('scroll', markMore, { passive: true });
  // The row's width changes with the glass (a turn, a theme's chip size) and is nothing until the sheet is laid out.
  const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(markMore) : null;
  watch?.observe(switcher);
  Object.assign(built, {
    sections: [holder, ...(cameras.length > 1 ? [switcher] : [])],
    paint: (states) => current?._update?.(states),
    destroy: () => {
      waiting += 1;
      watch?.disconnect();
      talker?.then((m) => m.destroy()).catch(() => {});
      holder.querySelectorAll('.hd-win__camera-layer').forEach((n) => {
        clearTimeout(n._leaveTimer);
        n._destroy?.();
        n._destroy = null;
      });
    },
    start: () => mount(camera, { later: liveAfterFrame }),
  });
  return built;
}
