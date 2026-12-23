/**
 * WebRTC to a Home Assistant camera, its signaling through our server
 * (`/api/ha-camera/webrtc`, api/ha_camera.py): the screen never talks to Home
 * Assistant and never holds its token. The media goes from Home Assistant's
 * go2rtc (or the camera's own WebRTC) to the screen, as Frigate's does.
 *
 * One socket per call, held while the call lasts: closing it is how Home
 * Assistant hears the call is over. The server says first what the peer
 * connection needs (`config`: ICE servers, a data channel, whether the camera
 * takes sound), then the screen offers, then the answer and candidates come
 * back both ways (trickle ICE, as Home Assistant's own player does it).
 */

import { wsUrl } from '../core/base.js';

/** How long the server has to say the camera's config, and then to answer. */
export const CONFIG_TIMEOUT_MS = 8000;
export const ANSWER_TIMEOUT_MS = 15000;

const failure = (code) => Object.assign(new Error(`ha_webrtc_${code}`), { code });

/**
 * Open a call to `entityId`. Resolves once the server has said the camera's
 * config, with the session: `iceServers`, `dataChannel`, `twoWayAudio`,
 * `offer(sdp)` (resolves to the answer `{ type, sdp }`), `candidate(init)`
 * for each of ours, `onCandidate` for each of theirs (any that came before it
 * was set are handed over when it is), `onEnd` once the call has ended after
 * the answer, and `close()`. Rejects with `code` (`no_webrtc`, `no_talk`,
 * `closed`, `timeout`, or Home Assistant's own).
 */
export function openHaWebRTC(entityId, { Socket = globalThis.WebSocket, url = null } = {}) {
  return new Promise((resolve, reject) => {
    let socket;
    try {
      socket = new Socket(url ?? wsUrl(`/api/ha-camera/webrtc?stream=${encodeURIComponent(entityId)}`));
    } catch {
      reject(failure('closed'));
      return;
    }
    let configured = false;
    let answered = null; // { resolve, reject } while an offer waits
    let answerTimer = null;
    let ended = false;
    const early = [];
    let onCandidate = null;

    const session = {
      iceServers: [],
      dataChannel: null,
      twoWayAudio: false,
      onEnd: null,
      get onCandidate() {
        return onCandidate;
      },
      set onCandidate(fn) {
        onCandidate = fn;
        while (fn && early.length) fn(early.shift());
      },
      offer(sdp) {
        if (ended) return Promise.reject(failure('closed'));
        return new Promise((ok, no) => {
          answered = { resolve: ok, reject: no };
          answerTimer = setTimeout(() => finish(failure('timeout')), ANSWER_TIMEOUT_MS);
          socket.send(JSON.stringify({ type: 'offer', sdp }));
        });
      },
      candidate(init) {
        if (ended || !init?.candidate) return;
        socket.send(JSON.stringify({
          type: 'candidate',
          candidate: { candidate: init.candidate, sdpMid: init.sdpMid ?? null, sdpMLineIndex: init.sdpMLineIndex ?? null },
        }));
      },
      close() {
        if (ended) return;
        ended = true;
        clearTimeout(configTimer);
        clearTimeout(answerTimer);
        try {
          socket.close();
        } catch {
          /* already closed */
        }
      },
    };

    // Ends the call: whatever waits hears why, and an answered call its end.
    const finish = (error) => {
      const wasEnded = ended;
      session.close();
      if (!configured) {
        reject(error);
        return;
      }
      if (answered) {
        const waiting = answered;
        answered = null;
        waiting.reject(error);
        return;
      }
      if (!wasEnded) session.onEnd?.(error);
    };

    const configTimer = setTimeout(() => finish(failure('timeout')), CONFIG_TIMEOUT_MS);

    socket.onmessage = (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      if (message?.type === 'config' && !configured) {
        configured = true;
        clearTimeout(configTimer);
        session.iceServers = Array.isArray(message.iceServers) ? message.iceServers : [];
        session.dataChannel = typeof message.dataChannel === 'string' ? message.dataChannel : null;
        session.twoWayAudio = message.two_way_audio === true;
        resolve(session);
      } else if (message?.type === 'answer' && answered) {
        clearTimeout(answerTimer);
        const waiting = answered;
        answered = null;
        waiting.resolve({ type: 'answer', sdp: String(message.sdp ?? '') });
      } else if (message?.type === 'candidate' && message.candidate?.candidate) {
        if (onCandidate) onCandidate(message.candidate);
        else early.push(message.candidate);
      } else if (message?.type === 'error') {
        finish(failure(String(message.code ?? 'failed')));
      }
    };
    socket.onerror = () => finish(failure('closed'));
    socket.onclose = () => finish(failure('closed'));
  });
}
