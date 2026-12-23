/**
 * Frigate access from the runtime.
 *
 * Every URL here points at *our* backend, never at Frigate. The panel does not
 * know Frigate's address and holds none of its credentials —
 * the one exception being WebRTC media, which flows go2rtc→panel directly
 * after our backend has relayed the signaling. That is deliberate: proxying
 * the media would put a video relay in the middle of a LAN stream for no
 * security benefit, since the SDP answer already scopes it to one session.
 */

import { withBase, wsUrl } from '../core/base.js';

const CAMERA_CACHE_TTL_MS = 60000;

/**
 * A Home Assistant camera is named by its entity id (`camera.front_door`); a
 * Frigate camera's name never has a dot. So the name alone says where the
 * picture comes from, everywhere a camera is named (backend ha/cameras.py).
 */
export const isHaCamera = (name) => typeof name === 'string' && /^camera\.[a-z0-9_]+$/.test(name);

/**
 * The player's API for a Home Assistant camera: its WebRTC (a call through our
 * server, runtime/ha-webrtc.js) where Home Assistant offers it, then its video
 * as MSE, then refreshing stills, all through our server. `webrtc` false (Home
 * Assistant streams the camera only as HLS) skips WebRTC without asking.
 */
export function haPlayerApi({ webrtc = false } = {}) {
  return {
    negotiateWebRTC: () => Promise.reject(new Error('ha_camera_no_webrtc')),
    // Its own code, fetched with the first call: most screens never make one.
    ...(webrtc ? { openWebRTC: (entityId) => import('./ha-webrtc.js').then((m) => m.openHaWebRTC(entityId)) } : {}),
    // Home Assistant starts the camera's stream for either: WebRTC goes alone
    // this long before MSE (HLS, a few seconds more) starts beside it.
    raceHeadStartMs: 4000,
    // Home Assistant starts a camera's stream when it is asked for: its first
    // part comes some seconds later (measured on Home Assistant 2026.12 with an
    // RTSP camera: 4 to 9 s). The poster shows meanwhile.
    mseStartMs: 15000,
    mseUrl: (entityId) => wsUrl(`/api/ha-camera/mse?stream=${encodeURIComponent(entityId)}`),
    mjpegUrl: (entityId) => withBase(`/api/ha-camera/mjpeg/${encodeURIComponent(entityId)}`),
    snapshotUrl: (entityId) => withBase(`/api/ha-camera/snapshot/${encodeURIComponent(entityId)}`),
  };
}

/**
 * Thrown by `getCamera` when the server has no Frigate connection at all: the
 * tile says "Cameras need Frigate" rather than blaming the camera's name.
 */
export class FrigateNotConfigured extends Error {
  constructor() {
    super('Frigate is not set up');
    this.code = 'not_configured';
  }
}

export function createFrigateApi() {
  let cameras = null;
  // Whether the last answer said the server has no Frigate connection.
  let notConfigured = false;
  let fetchedAt = 0;
  let inflight = null;
  // Home Assistant's cameras (`/api/ha-camera/cameras`), the same way.
  let haCameras = null;
  let haFetchedAt = 0;
  let haInflight = null;

  async function getJson(path, params = {}) {
    const url = new URL(withBase(path), window.location.origin);
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) url.searchParams.set(key, String(value));
    }
    const response = await fetch(url, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
    return response.json();
  }

  /**
   * The camera list, never waiting on a list the screen already holds.
   *
   * Past its minute the list used to be asked for again before the answer, so
   * the first camera opened after a quiet minute paid a round trip to the
   * server (and, behind it, to Frigate) before it could even name its stream.
   * Cameras change about as often as the house is rebuilt: the old list is
   * answered at once and a fresh one is fetched behind it, for the next ask.
   * Only a screen that has never had one waits (issue 135).
   */
  async function getCameras() {
    const fresh = cameras && Date.now() - fetchedAt < CAMERA_CACHE_TTL_MS;
    if (fresh) return cameras;
    if (cameras) {
      refresh().catch(() => {});
      return cameras;
    }
    return refresh();
  }

  function refresh() {
    // Collapse concurrent calls: a dashboard of six camera tiles mounting at
    // once must produce one request, not six.
    if (!inflight) {
      inflight = getJson('/api/frigate/cameras')
        .then((body) => {
          /* The backend never 5xxes this endpoint. Frigate being down comes
           * back as 200 {configured: true, cameras: [], error: ...}, and a
           * backend that has not finished starting as {configured: false,
           * cameras: []} — both of which used to be read as a healthy empty
           * house and cached for the full minute. During a deploy, every tile
           * on the wall said "Camera not found" and kept saying it long after
           * Frigate answered again.
           *
           * So an error is thrown as the failure it is — the caller can tell
           * "Frigate unreachable" from "no such camera" — and an unconfigured
           * answer resolves empty but is never cached, because the next ask
           * may land after the backend has its config. Only a healthy list
           * earns the 60 seconds. */
          if (body.error) throw new Error(String(body.error));
          const list = body.cameras ?? [];
          notConfigured = body.configured === false;
          if (body.configured !== false) {
            cameras = list;
            fetchedAt = Date.now();
          }
          return list;
        })
        .finally(() => {
          inflight = null;
        });
    }
    return inflight;
  }

  /** Home Assistant's cameras as a tile reads a camera: the same shape as
   *  Frigate's, its entity id as the stream's name, no stream when HA has none
   *  (the tile then shows refreshing stills). */
  function getHaCameras() {
    if (haCameras && Date.now() - haFetchedAt < CAMERA_CACHE_TTL_MS) return Promise.resolve(haCameras);
    if (!haInflight) {
      haInflight = getJson('/api/ha-camera/cameras')
        .then((body) => {
          if (body.error && haCameras) return haCameras;
          if (body.error) throw new Error(String(body.error));
          haCameras = (body.cameras ?? []).map((c) => ({
            name: c.entity_id,
            label: c.name,
            source: 'ha',
            // A camera HA cannot stream still plays: the ladder's MSE refuses
            // at once and the refreshing stills take over.
            default_stream: c.entity_id,
            substream: c.entity_id,
            can_stream: c.stream === true,
            // Home Assistant offers it over WebRTC, and takes sound back over that.
            webrtc: c.webrtc === true,
            two_way_audio: c.webrtc === true && c.two_way_audio === true,
            enabled: true,
          }));
          haFetchedAt = Date.now();
          return haCameras;
        })
        .finally(() => {
          haInflight = null;
        });
    }
    return haInflight;
  }

  const ha = haPlayerApi();
  const haWebRTC = haPlayerApi({ webrtc: true });

  return {
    getCameras,
    getHaCameras,
    isHaCamera,
    /** The player's API for this camera: Home Assistant's, or this (Frigate's). */
    playerApi(name) {
      if (!isHaCamera(name)) return this;
      const known = haCameras?.find((camera) => camera.name === name);
      return known?.webrtc ? haWebRTC : ha;
    },

    /**
     * Null means a healthy Frigate does not have this name; a server with no
     * Frigate at all throws FrigateNotConfigured. "Could not ask" —
     * the backend down, or a 200 whose body carries Frigate's own error —
     * throws instead, so a tile can say "Frigate unreachable" rather than
     * blaming a camera that is merely behind an outage.
     */
    async getCamera(name) {
      if (isHaCamera(name)) return (await getHaCameras()).find((camera) => camera.name === name) ?? null;
      const found = (await getCameras()).find((camera) => camera.name === name) ?? null;
      if (!found && notConfigured) throw new FrigateNotConfigured();
      return found;
    },

    async getEvents(camera, limit = 5) {
      // Events are Frigate's: a Home Assistant camera has none to show.
      if (isHaCamera(camera)) return [];
      const body = await getJson('/api/frigate/events', { camera, limit });
      return body.events ?? [];
    },

    snapshotUrl(camera) {
      if (isHaCamera(camera)) return ha.snapshotUrl(camera);
      return withBase(`/api/frigate/snapshot/${encodeURIComponent(camera)}`);
    },

    eventSnapshotUrl(eventId) {
      return withBase(`/api/frigate/events/${encodeURIComponent(eventId)}/snapshot`);
    },

    eventThumbnailUrl(eventId) {
      return withBase(`/api/frigate/events/${encodeURIComponent(eventId)}/snapshot?thumbnail=true`);
    },

    mseUrl(stream) {
      if (isHaCamera(stream)) return ha.mseUrl(stream);
      return wsUrl(`/api/frigate/mse?stream=${encodeURIComponent(stream)}`);
    },

    /** Frigate's MJPEG endpoint addresses a camera, not a go2rtc stream. */
    mjpegUrl(camera) {
      if (isHaCamera(camera)) return ha.mjpegUrl(camera);
      return withBase(`/api/frigate/mjpeg/${encodeURIComponent(camera)}`);
    },
  };
}
