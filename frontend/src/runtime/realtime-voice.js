/**
 * Realtime voice on a wall screen (#241, docs/REALTIME-VOICE.md): the page's
 * side of the server's realtime session.
 *
 * The wake word is still heard on the device by the screen's satellite. When
 * the house turned realtime voice on for this screen, the satellite starts no
 * Home Assistant pipeline and the agent tells the page (`homeframe-realtime`,
 * agent voice.py). Then, here:
 *
 * - the microphone opens at once (the intercom's path, intercom-audio.js:
 *   16 kHz mono PCM16, echo cancellation on), and what it hears goes up the
 *   session's socket, `/api/voice/realtime/session`, as soon as it is open;
 *   the first words, said while it opens, are kept and sent first;
 * - the answer comes back as 24 kHz PCM16 and is played as it arrives;
 * - talking over the answer stops it at once, decided here on the screen
 *   (barge-in.js, the same for every backend): playback stops, the server is
 *   told `stop` and the provider stops talking; the provider's own
 *   `interrupt`, when it hears it first, does the same. The `stop` says how
 *   much of the answer this speaker played (`played_ms`), so the provider's
 *   history holds only what the person heard (#325);
 * - the edge light and the pill are the satellite's (`homeframe-voice`
 *   events, voice-indicator.js): Listening… while it listens, the answer's
 *   words while it speaks;
 * - after an answer, it listens on without the wake word as the house's
 *   follow-up setting says (the server's `hello`, the same setting the
 *   wall's agent has for Home Assistant's pipeline): `asked`, only when the
 *   answer asked something back (it ends with a question mark, Home
 *   Assistant's own rule); `always`, after every answer. Then it ends after
 *   the follow-up window (`FOLLOW_UP_MS`, barge-in.js) with nothing said and
 *   nothing answered, at the server's limit, or on an error.
 *
 * - On a tablet or a phone (the Homeframe app, `mic: 'host'`), the page has
 *   no microphone of its own: a WebView on the server's plain http address
 *   is no secure context, so it has no `getUserMedia`. The app's satellite
 *   hands its own microphone's sound in (`window.__hfMic`, `hostMic` below;
 *   tablet voice/RealtimeHandOver.kt, ios-app Voice/RealtimeHandOver.swift).
 *   The app says whether that sound is echo-cancelled (`aec`).
 *
 * - The provider never hears the answer itself (#328, mic-gate.js): while it
 *   sounds, and for a short tail after, the microphone's sound is held on
 *   the screen. With echo cancellation the person can still talk over it,
 *   decided here; without (or with the screen's Talk over answers off), the
 *   screen waits for its answer to finish. Follow-up listening starts when
 *   the answer finished on this speaker, not when the server says it ended.
 *
 * The provider's key never reaches the screen: the page talks to Homeframe,
 * which talks to the provider. When the server refuses the session (no key,
 * the provider failing), it has already told the agent to hand the request
 * to Home Assistant's pipeline; the page just steps aside. When this page
 * has no microphone, it asks the server to do that (`handback`).
 */

import { wsUrl } from '../core/base.js';
import { FOLLOW_UP_MS } from './barge-in.js';
import { fromPcm16, openMic } from './intercom-audio.js';
import { createMicGate, DUPLEX_TAIL_MS, HALF_TAIL_MS } from './mic-gate.js';

export const REALTIME_EVENT = 'homeframe-realtime';
const VOICE_EVENT = 'homeframe-voice';
export const PLAY_RATE = 24_000;
/** Nothing said and nothing answered for this long: the conversation is over. */
/** The one follow-up window (barge-in.js), the same for every backend. */
export const QUIET_MS = FOLLOW_UP_MS;
/** What is heard before the socket opens: about 4 s of 64 ms chunks. */
const EARLY_CHUNKS = 64;
/**
 * With `asked`, an answer that asked nothing ends the conversation this long
 * after its last sound: more of it may still come (a tool's answer), or the
 * person may go on at once.
 */
export const END_GRACE_MS = 1200;

/**
 * The app's microphone (`mic: 'host'`): the app calls `window.__hfMic` with a
 * list of base64 chunks of 16 kHz mono PCM16 and hears 1 while it listens.
 * Once closed it is gone, and the app hears that the conversation ended.
 */
export function hostMic(win, onChunk, detail = {}) {
  const take = (list) => {
    for (const text of Array.isArray(list) ? list : []) {
      const raw = win.atob(String(text));
      const pcm = new Int16Array(raw.length >> 1);
      for (let i = 0; i < pcm.length; i += 1) {
        const v = raw.charCodeAt(2 * i) | (raw.charCodeAt(2 * i + 1) << 8);
        pcm[i] = v > 0x7fff ? v - 0x10000 : v;
      }
      if (pcm.length) onChunk(pcm);
    }
    return 1;
  };
  win.__hfMic = take;
  return Promise.resolve({
    echoCancelled: detail?.aec === true,
    close() { if (win.__hfMic === take) win.__hfMic = null; },
  });
}

/** Home Assistant's rule for "the answer asked something back". */
export function asksBack(text) {
  return /[?？؟]\s*$/.test(String(text || ''));
}

export function createRealtimeVoice({ win = window, mic = openMic, quietMs = QUIET_MS, clock = () => Date.now() } = {}) {
  let live = null;

  function say(state, text = '') {
    const detail = { state, source: 'realtime', ...(text ? { text } : {}) };
    win.__hfVoice = detail;
    win.dispatchEvent(new win.CustomEvent(VOICE_EVENT, { detail }));
  }

  async function start(detail = {}) {
    if (live) return live;
    const listen = detail?.mic === 'host' ? hostMic : mic;
    const AudioCtx = win.AudioContext ?? win.webkitAudioContext;
    const speaker = new AudioCtx({ sampleRate: PLAY_RATE });
    const socket = new win.WebSocket(wsUrl('/api/voice/realtime/session', win));
    socket.binaryType = 'arraybuffer';
    const session = {
      socket, speaker, ended: false, opened: false, playing: new Set(), playAt: 0,
      early: [], quiet: null, said: '', microphone: null, followUp: 'always', ending: null,
      clips: [], answerOver: false,
      talkOver: 'auto', echoCancelled: detail?.mic === 'host' ? detail?.aec === true : true, gate: null,
    };
    // The screen's choice (the server's `hello`) and its microphone's echo cancellation.
    const regate = () => {
      session.gate = createMicGate({ choice: session.talkOver, echoCancelled: session.echoCancelled, clock });
    };
    regate();
    live = session;
    win.__hfRealtime = session;
    say('listening');

    const end = (state = 'idle', text = '') => {
      if (session.ended) return;
      session.ended = true;
      win.clearTimeout(session.quiet);
      win.clearTimeout(session.ending);
      session.microphone?.close();
      stopPlaying();
      try { socket.close(); } catch { /* already closed */ }
      speaker.close?.();
      if (live === session) live = null;
      say(state, text);
      if (state === 'error') win.setTimeout(() => { if (!live) say('idle'); }, 4000);
    };
    session.end = end;
    const stillTalking = () => {
      // More sound, or the person went on: not over yet.
      win.clearTimeout(session.ending);
      session.ending = null;
    };
    const quietAgain = () => {
      win.clearTimeout(session.quiet);
      session.quiet = win.setTimeout(() => {
        // Still speaking an answer: it is not quiet.
        if (speaker.currentTime < session.playAt) return quietAgain();
        try { socket.send(JSON.stringify({ type: 'bye' })); } catch { /* closing anyway */ }
        end('idle');
      }, quietMs);
    };
    function stopPlaying() {
      for (const node of session.playing) {
        try { node.stop(); } catch { /* not started or already done */ }
      }
      session.playing.clear();
      session.playAt = 0;
    }
    function play(buffer) {
      const floats = fromPcm16(buffer);
      if (!floats.length) return;
      const clip = speaker.createBuffer(1, floats.length, PLAY_RATE);
      clip.copyToChannel(floats, 0);
      const node = speaker.createBufferSource();
      node.buffer = clip;
      node.connect(speaker.destination);
      const now = speaker.currentTime;
      if (session.playAt < now) session.playAt = now + 0.05;
      // The first sound of the next answer: the count of what was heard starts again.
      if (session.answerOver) { session.clips = []; session.answerOver = false; }
      session.clips.push({ at: session.playAt, duration: clip.duration });
      node.start(session.playAt);
      session.playAt += clip.duration;
      session.playing.add(node);
      node.onended = () => session.playing.delete(node);
    }

    // Talked over: the answer stops now, and it listens (whoever noticed first).
    // After the screen stopped an answer, the provider's last pieces of it may
    // still be on the way: dropped until it says the answer ended, or until a
    // pause long enough to be the start of the next answer.
    let dropping = false;
    let droppedAt = 0;
    // The speaker's own delay: the answer is still coming out after the page played it.
    const lag = () => Number(speaker.outputLatency || speaker.baseLatency || 0);
    // How much of this answer came out of the speaker, in ms: the provider's
    // history is cut to it (OpenAI, `conversation.item.truncate`, #325).
    const playedMs = () => {
      const heardTo = speaker.currentTime - lag();
      let seconds = 0;
      for (const clip of session.clips) seconds += Math.min(clip.duration, Math.max(0, heardTo - clip.at));
      return Math.round(seconds * 1000);
    };
    // The answer stops; the server hears how much of it was played.
    const talkedOver = () => {
      const played = playedMs();
      session.answerOver = true;
      dropping = true;
      droppedAt = Date.now();
      stopPlaying();
      session.said = '';
      say('listening');
      if (socket.readyState === 1) socket.send(JSON.stringify({ type: 'stop', played_ms: played }));
    };
    const answering = () => session.playing.size > 0 || speaker.currentTime < session.playAt + lag();
    const tailMs = () => (session.gate.mode === 'half' ? HALF_TAIL_MS : DUPLEX_TAIL_MS);

    socket.onopen = () => {
      session.opened = true;
      for (const chunk of session.early) socket.send(chunk.buffer);
      session.early = [];
      quietAgain();
    };
    socket.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        if (dropping) {
          if (Date.now() - droppedAt < 700) { droppedAt = Date.now(); return; }
          dropping = false;
        }
        if (!session.playing.size && speaker.currentTime >= session.playAt) say('replying', session.said);
        stillTalking();
        session.spoke = true;
        play(event.data);
        quietAgain();
        return;
      }
      let message;
      try { message = JSON.parse(event.data); } catch { return; }
      if (message?.type === 'hello') {
        session.followUp = message.follow_up === 'always' ? 'always' : 'asked';
        const choice = ['on', 'off'].includes(message.talk_over) ? message.talk_over : 'auto';
        if (choice !== session.talkOver) { session.talkOver = choice; regate(); }
      } else if (message?.type === 'interrupt') {
        if (answering()) talkedOver();
      } else if (message?.type === 'said') {
        session.said = String(message.text || '');
        if (session.playing.size) say('replying', session.said);
      } else if (message?.type === 'done') {
        dropping = false;
        session.answerOver = true;
        // Until the answer finished on this speaker, and its echo with it.
        const left = Math.max(0, session.playAt + lag() - speaker.currentTime) + tailMs() / 1000;
        const over = session.followUp === 'asked' && session.spoke && !asksBack(session.said);
        session.spoke = false;
        if (over) {
          // It asked nothing back: the conversation ends with the answer.
          stillTalking();
          session.ending = win.setTimeout(() => {
            if (session.ended || session.playing.size) return;
            try { socket.send(JSON.stringify({ type: 'bye' })); } catch { /* closing anyway */ }
            end('idle');
          }, left * 1000 + END_GRACE_MS);
        }
        win.setTimeout(() => {
          if (!session.ended && !session.playing.size) { session.said = ''; say('listening'); }
        }, left * 1000);
        quietAgain();
      } else if (message?.type === 'error') {
        end('error', '');
      }
    };
    // Ended, or refused (4403, 4409, 4502, 4503) and handed back by the
    // server: Home Assistant's own run shows from here.
    socket.onclose = () => end('idle');
    socket.onerror = () => {};

    try {
      session.microphone = await listen(win, (chunk) => {
        if (session.ended) return;
        const heard = session.gate.hear(chunk, answering());
        if (heard.barge) {
          // Talked over: the answer stops now; what was said goes up once
          // the gate is sure it was the person (mic-gate.js).
          talkedOver();
        }
        if (heard.speech && session.opened) {
          quietAgain();
          // The person, not the answer's echo: the conversation goes on.
          stillTalking();
        }
        for (const sound of heard.send) {
          if (session.opened && socket.readyState === 1) socket.send(sound.buffer);
          else if (session.early.length < EARLY_CHUNKS) session.early.push(sound);
        }
      }, detail);
      if (session.ended) session.microphone.close();
      else if (typeof session.microphone?.echoCancelled === 'boolean'
        && session.microphone.echoCancelled !== session.echoCancelled) {
        session.echoCancelled = session.microphone.echoCancelled;
        regate();
      }
    } catch {
      // No microphone in this page: the satellite's own goes to Home Assistant.
      const handBack = () => {
        try { socket.send(JSON.stringify({ type: 'handback' })); } catch { /* closing anyway */ }
        end('idle');
      };
      if (socket.readyState === 1) handBack();
      else socket.onopen = handBack;
    }
    return session;
  }

  return {
    start,
    get active() { return live !== null; },
    stop() { live?.end('idle'); },
  };
}

let shared = null;

/** The agent's word (`homeframe-realtime`, index.js loads this module then). */
export function startRealtime(detail, { win = window } = {}) {
  if (detail?.action !== 'start') return null;
  shared = shared ?? createRealtimeVoice({ win });
  return shared.start(detail);
}
