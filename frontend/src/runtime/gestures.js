/**
 * Hand gestures on a wall screen (#241, docs/help/hand-gestures.md): the
 * page's browser looks for a hand on the screen's own camera and says which
 * gesture it saw. What each one does is the server's (the admin's mapping,
 * the `homeframe_gesture` event in Home Assistant).
 *
 * - **When.** Only while the screen's agent lends the page the camera
 *   (agent camera.py `GestureCamera`): gestures on for this screen, the
 *   screen awake, and nothing else wanting the camera (the house camera's
 *   stream, the admin's test, a call). The agent says so on the window
 *   (`homeframe-gesture-camera`, `{look, fps}`; the last of it in
 *   `window.__hfGestureCamera`), and says `look: false` the moment the camera
 *   is wanted elsewhere: the camera is closed then, at once. The page also
 *   stops while it is hidden.
 * - **On the screen only.** The pictures go to MediaPipe's Gesture
 *   Recognizer (Apache-2.0, WebAssembly, served by this server with its
 *   model: never a CDN), a few times a second, small (320x240), and are
 *   never kept, drawn or sent. Only the gesture's name leaves the page
 *   (`POST /api/screen/gestures/heard`).
 * - **Loaded on demand.** This file and the recognizer are fetched the
 *   first time the agent says to look: a screen without gestures never
 *   loads them (the start-up budget, scripts/check-bundle-budget.mjs).
 * - **What it costs.** Each look is timed. When the looks take more than a
 *   third of one processor core at this rate, the rate halves (to 2 a second
 *   at the least); when even then they take more than half a core, the page
 *   stops and tells the server (`too-slow`), which turns gestures off for
 *   this screen and says why in the admin (gesture-tracker.js `nextRate`).
 */

import { postJson } from './api.js';
import { withBase } from '../core/base.js';
import { createGestureTracker, nextRate } from './gesture-tracker.js';

export const GESTURE_CAMERA_EVENT = 'homeframe-gesture-camera';
export const HEARD_PATH = '/api/screen/gestures/heard';
export const TOO_SLOW_PATH = '/api/screen/gestures/too-slow';
/** Where the recognizer is served (vite.config.js `mediapipeFiles`). */
export const VENDOR = '/assets/vendor/mediapipe';
export const DEFAULT_FPS = 4;
const MAX_FPS = 5;
const MIN_FPS = 1;
const WIDTH = 320;
const HEIGHT = 240;

/** The served rate, kept to 1..5; anything else is the default. Pure. */
export function servedFps(value) {
  return Number.isFinite(value) && value >= MIN_FPS && value <= MAX_FPS ? value : DEFAULT_FPS;
}

/** The recognizer's answer for one picture as the tracker's frame. Pure. */
export function frameOf(result, at) {
  const best = result?.gestures?.[0]?.[0];
  const marks = result?.landmarks?.[0];
  return {
    at,
    category: best?.categoryName ?? null,
    score: Number(best?.score) || 0,
    landmarks: Array.isArray(marks) && marks.length >= 21 ? marks.map((p) => [p.x, p.y]) : null,
  };
}

/** MediaPipe's Gesture Recognizer, from this server, on the processor (a Pi has no GPU to spare). */
export async function loadRecognizer(win = window) {
  const base = withBase(VENDOR);
  const vision = await import(/* @vite-ignore */ `${base}/vision_bundle.mjs`);
  const files = await vision.FilesetResolver.forVisionTasks(`${base}/wasm`);
  return vision.GestureRecognizer.createFromOptions(files, {
    baseOptions: { modelAssetPath: `${base}/gesture_recognizer.task`, delegate: 'CPU' },
    runningMode: 'VIDEO',
    numHands: 1,
    canvas: win.document.createElement('canvas'),
  });
}

/**
 * The page's gestures. `wanted({look, fps})` is the agent's word; the camera
 * is open exactly while it says look (and the page is shown). Returns
 * { wanted, stop, state() }; never throws.
 */
export function createGestures({
  win = window, post = postJson, load = loadRecognizer, now = () => win.performance.now(),
  tracker = createGestureTracker(),
} = {}) {
  let recognizer = null;
  let loading = null;
  let stream = null;
  let video = null;
  let timer = null;
  let look = false;
  let fps = DEFAULT_FPS;
  let samples = [];
  let stopped = false;
  let opening = false;
  let state = 'off';

  function visible() {
    return win.document.visibilityState !== 'hidden';
  }

  function closeCamera() {
    if (timer !== null) { win.clearTimeout(timer); timer = null; }
    stream?.getTracks?.().forEach((track) => track.stop());
    stream = null;
    if (video) { video.srcObject = null; video = null; }
    tracker.reset();
  }

  async function openCamera() {
    if (stream || opening) return;
    opening = true;
    try {
      if (!recognizer) {
        loading ??= load(win);
        recognizer = await loading;
      }
      if (!look || stopped || !visible()) return;
      const got = await win.navigator.mediaDevices.getUserMedia({
        audio: false, video: { width: { ideal: WIDTH }, height: { ideal: HEIGHT }, frameRate: { ideal: 10 } },
      });
      if (!look || stopped || !visible()) { got.getTracks().forEach((track) => track.stop()); return; }
      stream = got;
      video = win.document.createElement('video');
      video.muted = true;
      video.playsInline = true;
      video.srcObject = stream;
      await video.play?.();
      state = 'looking';
      schedule();
    } catch {
      // No camera, or the recognizer did not load: nothing on the glass; asked again when told again.
      loading = recognizer ? loading : null;
      state = 'failed';
      closeCamera();
    } finally {
      opening = false;
    }
  }

  function schedule() {
    if (timer !== null || !stream) return;
    timer = win.setTimeout(step, 1000 / fps);
  }

  function step() {
    timer = null;
    if (!stream || !video || !recognizer) return;
    if (video.readyState >= 2) {
      const at = now();
      let result = null;
      try {
        result = recognizer.recognizeForVideo(video, at);
      } catch {
        result = null;
      }
      const took = now() - at;
      samples.push(took);
      if (samples.length > 40) samples = samples.slice(-40);
      const gesture = result ? tracker.frame(frameOf(result, at)) : null;
      if (gesture) post(HEARD_PATH, { gesture }).catch(() => {});
      const rate = nextRate(samples, fps);
      if (rate === null) {
        tooSlow(samples.slice(-20));
        return;
      }
      if (rate !== fps) { fps = rate; samples = []; }
    }
    schedule();
  }

  function tooSlow(recent) {
    stopped = true;
    state = 'too_slow';
    closeCamera();
    const ms = Math.round(recent.reduce((sum, v) => sum + v, 0) / Math.max(1, recent.length));
    post(TOO_SLOW_PATH, { ms }).catch(() => {});
  }

  function follow() {
    if (look && !stopped && visible()) openCamera();
    else {
      closeCamera();
      if (state === 'looking') state = 'off';
    }
  }

  function wanted(detail) {
    const nextLook = detail?.look === true;
    const nextFps = servedFps(Number(detail?.fps));
    // Turned on again after a stop the server heard: a new start.
    if (nextLook && !look) { stopped = false; samples = []; fps = nextFps; }
    look = nextLook;
    follow();
  }

  const onVisibility = () => follow();
  win.document.addEventListener('visibilitychange', onVisibility);

  return {
    wanted,
    state: () => state,
    get fps() { return fps; },
    stop() {
      look = false;
      win.document.removeEventListener('visibilitychange', onVisibility);
      closeCamera();
      recognizer?.close?.();
      recognizer = null;
    },
  };
}
