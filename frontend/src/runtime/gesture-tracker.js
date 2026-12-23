/**
 * Frames in, gestures out, once each (#241): the wall screen's half of hand
 * gestures, the same rules as the tablet's (tablet Gestures.kt
 * `GestureTracker`), so a hand does the same in front of either.
 *
 * A frame is what MediaPipe's Gesture Recognizer gives for one picture: its
 * best category (`Open_Palm`, `ILoveYou`; `None` is none) and score, and the
 * hand's 21 landmarks as [x, y] in 0..1 of the picture as the camera sees it
 * (not mirrored), or none when no hand was found.
 *
 * A pose (open palm, thumbs up...) counts when the recognizer says it, sure
 * enough (`minScore`), in `holdFrames` frames in a row, with the palm held
 * still (`stillMax`): a hand passing by, or one sweeping across, is not a
 * pose. A swipe is the palm crossing at least `swipeMin` of the picture
 * sideways within `swipeWindowMs`, more across than up or down. After a
 * gesture nothing more is told for `cooldownMs`, and the same pose is told
 * again only after the hand drops or changes: holding a palm up pauses the
 * music once, not every second.
 *
 * The camera looks at the person, so moving to their left moves the hand to
 * the picture's right (`mirrored` when the picture is already flipped).
 * Pure: no camera, no clock; the tests play the tablet's recordings
 * through it (tv-app/tablet/src/test/resources/gestures).
 */

/** The server's names (backend models/panel.py `GESTURES`), by MediaPipe's category. */
export const CATEGORIES = {
  Open_Palm: 'open_palm',
  Closed_Fist: 'closed_fist',
  Pointing_Up: 'pointing_up',
  Thumb_Up: 'thumb_up',
  Thumb_Down: 'thumb_down',
  Victory: 'victory',
  ILoveYou: 'i_love_you',
};

export const SWIPES = ['swipe_left', 'swipe_right'];

/** The server's name for a recognizer category; null for `None` or one it does not know. */
export function ofCategory(name) {
  return Object.hasOwn(CATEGORIES, name ?? '') ? CATEGORIES[name] : null;
}

/** The palm's middle: the wrist and the four knuckles (MediaPipe's 0, 5, 9, 13, 17). */
export function palmOf(landmarks) {
  if (!Array.isArray(landmarks) || landmarks.length < 21) return null;
  const idx = [0, 5, 9, 13, 17];
  const x = idx.reduce((sum, i) => sum + landmarks[i][0], 0) / idx.length;
  const y = idx.reduce((sum, i) => sum + landmarks[i][1], 0) / idx.length;
  return [x, y];
}

export function createGestureTracker({
  holdFrames = 2,
  minScore = 0.6,
  stillMax = 0.08,
  swipeMin = 0.25,
  swipeWindowMs = 1000,
  cooldownMs = 1500,
  // A frame further than this after the last one starts afresh (the camera paused).
  gapMs = 1500,
  mirrored = false,
} = {}) {
  let track = [];
  let streakOf = null;
  let streak = [];
  let latched = null;
  let quietUntil = -Infinity;
  let last = null;

  function afresh() {
    track = []; streak = []; streakOf = null; latched = null;
  }

  function reset() {
    afresh();
    last = null;
  }

  function tell(gesture, at) {
    if (at < quietUntil) return null;
    quietUntil = at + cooldownMs;
    latched = gesture;
    return gesture;
  }

  function swipe() {
    if (track.length < 2) return null;
    const [x0, y0] = track[0][1];
    const [x1, y1] = track[track.length - 1][1];
    const dx = x1 - x0;
    const dy = y1 - y0;
    if (Math.abs(dx) < swipeMin || Math.abs(dx) < 2 * Math.abs(dy)) return null;
    // Unmirrored, the picture's right is the person's left.
    const towardTheirLeft = mirrored ? dx < 0 : dx > 0;
    return towardTheirLeft ? 'swipe_left' : 'swipe_right';
  }

  function spread(points) {
    const xs = points.map((p) => p[0]);
    const ys = points.map((p) => p[1]);
    return Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  }

  /** One frame `{at, category, score, landmarks}`: the gesture it completes, or null. */
  function frame({ at, category = null, score = 0, landmarks = null }) {
    if (last !== null && at - last > gapMs) afresh();
    last = at;
    const palm = palmOf(landmarks);
    if (palm === null) {
      // No hand: the next pose is a new one.
      afresh();
      return null;
    }
    track.push([at, palm]);
    while (track.length > 0 && at - track[0][0] > swipeWindowMs) track.shift();

    const swiped = swipe();
    if (swiped !== null) {
      track = []; streak = []; streakOf = null;
      return tell(swiped, at);
    }

    const pose = score >= minScore ? ofCategory(category) : null;
    if (pose !== streakOf) { streak = []; streakOf = pose; }
    const afterSwipe = SWIPES.includes(latched);
    if (pose === null) {
      if (!afterSwipe) latched = null;
      return null;
    }
    streak.push(palm);
    // After a swipe the hand drops before it makes a pose: the palm that swiped is not a pause.
    if (streak.length < holdFrames || pose === latched || afterSwipe) return null;
    if (spread(streak.slice(-holdFrames)) > stillMax) return null;
    return tell(pose, at);
  }

  return { frame, reset };
}

/**
 * What one look costs the screen's processor (#241): the share of one core
 * the recognizer takes at `fps` when a look takes `ms`. Pure.
 *
 * Aimed under `MAX_SHARE` of one core; at the slowest rate it may take up to
 * `STOP_SHARE` (a Raspberry Pi 4 has four cores: a half of one is an eighth
 * of the Pi), and past that the screen is too slow for gestures. Measured
 * on a busy x86 server core with no hand in view: about 77 ms a look, 31%
 * of a core at 4 a second (December 2026).
 */
export const MAX_SHARE = 0.35;
export const STOP_SHARE = 0.5;
export function coreShare(ms, fps) {
  return (ms * fps) / 1000;
}

/**
 * The rate to look at after looks took these milliseconds (`samples`, the
 * newest last): the same while the share is under `MAX_SHARE`; otherwise
 * half (never under `minFps`), measured again from there; at `minFps`, the
 * same while under `STOP_SHARE`, else `null`: too slow. Too few samples yet
 * (the first looks warm the recognizer up): the same. Pure.
 */
export function nextRate(samples, fps, { minFps = 2, warmup = 5, window = 20 } = {}) {
  if (samples.length < warmup + window) return fps;
  const recent = samples.slice(-window);
  const ms = recent.reduce((sum, v) => sum + v, 0) / recent.length;
  if (coreShare(ms, fps) <= MAX_SHARE) return fps;
  if (fps > minFps) return Math.max(minFps, fps / 2);
  return coreShare(ms, fps) <= STOP_SHARE ? fps : null;
}
