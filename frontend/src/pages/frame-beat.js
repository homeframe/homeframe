/**
 * When a Frame changes its photo (pages/frame.js, #412).
 *
 * The changes stand on a fixed beat, one every interval, rather than one
 * interval after the last photo was up: the time each photo takes to load
 * would otherwise add up, and Frames set to change one after another would
 * wander together within a day.
 *
 *   alone            the beat starts at the load; with an offset the first
 *                    change comes that much later, and the rest follow it
 *   taking turns     the beat is the server's clock, and each Frame of the
 *                    room stands at its own equal share of the interval, so
 *                    one that reloads or wakes is back in its place
 *
 * A photo that came up between beats (a press on Next, a clip that ended, a
 * slow load) keeps the glass for at least half an interval, and the one after
 * it is on the beat again.
 */

import { leadMs } from '../core/photo-pace.js';
import { mono, serverNow } from '../core/server-clock.js';

export class Beat {
  constructor() {
    this._start = null;
    /** Seconds after the load, and the Frame's place in its room, from the manifest. */
    this.offset = 0;
    this.turn = null;
  }

  /** As after a load: the next question starts the beat. */
  restart() {
    this._start = null;
  }

  /** Ms from now to the next change, for photos that show `interval` ms. */
  wait(interval) {
    this._start ??= mono();
    const { place, of } = this.turn ?? {};
    // How long since the beat's first stroke; negative while it is ahead.
    let since = mono() - this._start - leadMs(this.offset, interval);
    if (of > 1) since = serverNow() - (interval * place) / of;
    const left = since < 0 ? interval - since : interval - (since % interval);
    return left < interval / 2 ? left + interval : left;
  }
}
