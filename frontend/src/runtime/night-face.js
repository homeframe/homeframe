/**
 * The night controls' face (screensaver.js, `night`), with the rich resting
 * faces in their on-demand part (./rest-faces.js): only a screen resting at
 * night with buttons wears it, so the start-up bundle does not carry it
 * (NFR-2). Its styles stay at start (runtime/css/faces/night.css): the
 * board's own night look shares them.
 */

import { NAME, el, setText } from '../core/dom.js';
import { everyMinute } from '../core/minute.js';
import { settleRepaint } from '../core/motion.js';
import { formatTime } from '../core/format.js';

/**
 * The night face: the time, small and dim, and a few things you can press.
 *
 * Not a dimmed dashboard. A dashboard at eight per cent still has cameras,
 * graphs and six domain colors in it — all light in a dark room, and none
 * of it wanted at three in the morning. This is the opposite: near-black, no
 * fills, and a handful of outlined targets along the bottom where a hand
 * lands and a sleeve does not.
 *
 * The buttons are real, which is why this mode is not `aria-hidden` like the
 * others: a tap here does the thing rather than being swallowed as a wake.
 *
 * @param {import('./screensaver.js').ScreensaverHost} host its minute is kept
 *   on the host (`_clockTimer`), so waking stops it.
 */
export function buildNight(host) {
  const time = el('div', { class: 'hd-night__time' });
  const paint = () => {
    setText(time, formatTime(new Date()));
    // The minute's repaint must reach every swapchain buffer, or the last
    // digit alternates old/new on the Pi's stale-buffer class (c3a2339).
    settleRepaint(time);
  };
  paint();
  // On the minute boundary, with every other clock on the wall
  // (core/minute.js); the 10s interval this replaces repainted the same
  // string five times a minute and still turned the minute late.
  host._clockTimer?.();
  host._clockTimer = everyMinute(paint);

  const buttons = (host._ambientConfig()?.night_buttons ?? []).slice(0, 4);
  return el('div', {
    class: 'hd-night',
    children: [
      time,
      buttons.length
        ? el('div', {
            class: 'hd-night__row',
            children: buttons.map((button) =>
              el('button', {
                class: 'hd-night__btn',
                attrs: { type: 'button', ...NAME },
                text: button.label ?? '',
                on: {
                  click: (event) => {
                    // Stops the tap being read as "wake the panel", which is
                    // what every other touch on this layer means.
                    event.stopPropagation();
                    host._onNightAction?.(button);
                  },
                },
              }),
            ),
          })
        : null,
    ],
  });
}
