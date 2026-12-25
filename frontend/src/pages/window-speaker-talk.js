/**
 * Push to talk to speakers (#313): pick speakers, hold the button and speak,
 * let go and it plays there (backend api/speaker_talk.py: Home Assistant's
 * `media_player.play_media`, an announcement on Music Assistant's speakers).
 *
 * The house menu offers it on a grown-up's screen with a microphone the page
 * can use (window-menu.js); the server refuses a kid's or a guest's as well.
 * The clip is the intercom's recorder's WAV (runtime/intercom-audio.js): every
 * speaker Home Assistant drives plays a WAV, where MediaRecorder's WebM or
 * MP4 would not play on some. Code on demand (core/lazy.js): this file loads
 * when the entry is pressed.
 */

import { el, setText } from '../core/dom.js';
import { withBase } from '../core/base.js';
import { isolate } from '../core/format.js';
import { formatList, t } from '../core/i18n.js';
import '../core/ondemand-words.js';
import { getJson } from '../runtime/api.js';
import { recordMessage } from '../runtime/intercom-audio.js';
import { chip, chips, sheetNote } from './window-parts.js';

/** A press shorter than this is a tap, not a message: nothing is sent. */
export const SHORTEST_MS = 400;
/** The longest message, as the server takes it. */
export const LONGEST_S = 20;

function csrf() {
  const match = globalThis.document?.cookie.match(/(?:^|;\s*)hadash_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : '';
}

/** Send one clip to `speakers`; resolves to the server's answer, or throws with its status. */
export async function sendTalk(speakers, wav, fetchImpl = globalThis.fetch) {
  const query = new URLSearchParams(speakers.map((id) => ['to', id]));
  const response = await fetchImpl(new URL(withBase(`/api/speaker-talk?${query}`), globalThis.location.origin), {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'audio/wav', Accept: 'application/json', 'X-CSRF-Token': csrf() },
    body: wav,
  });
  if (!response.ok) throw Object.assign(new Error(`speaker talk ${response.status}`), { status: response.status });
  return response.json();
}

/**
 * The sheet, for `w.openBuilt`. `deps` are seams for the tests: the list,
 * the recorder and the sender.
 */
export function speakerTalkSheet(w, {
  load = () => getJson('/api/speaker-talk', {}, 8000),
  record = (opts) => recordMessage(opts),
  send = sendTalk,
  now = () => Date.now(),
} = {}) {
  const picked = new Set();
  let list = [];
  const pickers = el('div', { class: 'hd-win__chips' });
  const note = sheetNote(t('speakerTalk.loading'));
  const hint = sheetNote(t('speakerTalk.hint', { seconds: LONGEST_S }));
  const say = (text) => setText(note, text);
  const names = () => list.filter((s) => picked.has(s.entity_id)).map((s) => isolate(s.name));

  function paintPickers() {
    pickers.replaceChildren(...list.map((speaker) => {
      const on = picked.has(speaker.entity_id);
      const node = chip(speaker.name, () => {
        if (picked.has(speaker.entity_id)) picked.delete(speaker.entity_id);
        else picked.add(speaker.entity_id);
        paintPickers();
        say(picked.size ? t('speakerTalk.ready', { names: formatList(names()) }) : t('speakerTalk.pick'));
      }, { iconName: 'speaker', label: speaker.room ? t('speakerTalk.inRoom', { name: speaker.name, room: speaker.room }) : null });
      node.setAttribute('aria-pressed', String(on));
      node.classList.toggle('is-solid', on);
      return node;
    }));
  }

  /* --- the button: held, it records; let go, it sends ------------------- */
  let recording = null;
  let pending = null;
  /** When the microphone opened: what a message's length counts from. */
  let openedAt = 0;
  let held = false;
  const button = chip(t('speakerTalk.hold'), () => {}, { iconName: 'mic', solid: true });
  button.classList.add('hd-win__talk');
  button.disabled = true;

  const press = (event) => {
    event?.preventDefault?.();
    if (held || !picked.size) return;
    held = true;
    openedAt = 0;
    button.setAttribute('aria-pressed', 'true');
    setText(button.querySelector('span'), t('speakerTalk.listening'));
    say(t('speakerTalk.recording', { names: formatList(names()) }));
    pending = Promise.resolve(record({ maxSeconds: LONGEST_S })).then((r) => {
      recording = r;
      openedAt = now();
      return r;
    }, () => {
      held = false;
      reset();
      say(t('speakerTalk.noMic'));
      return null;
    });
  };

  function reset() {
    button.setAttribute('aria-pressed', 'false');
    setText(button.querySelector('span'), t('speakerTalk.hold'));
  }

  const letGo = async () => {
    if (!held) return;
    held = false;
    reset();
    const releasedAt = now();
    const r = recording ?? await pending;
    recording = null;
    if (!r) return;
    // Let go before the microphone opened, or a tap: nothing to send.
    if (releasedAt - openedAt < SHORTEST_MS) {
      r.cancel();
      say(t('speakerTalk.tooShort'));
      return;
    }
    const wav = r.stop();
    const to = [...picked];
    say(t('speakerTalk.sending'));
    try {
      const answer = await send(to, wav);
      const played = list.filter((s) => (answer?.played ?? to).includes(s.entity_id)).map((s) => isolate(s.name));
      say(t('speakerTalk.played', { names: formatList(played) }));
    } catch (error) {
      say(error?.status === 403 ? t('access.ask_adult') : error?.status === 503 ? t('speakerTalk.noAddress') : t('speakerTalk.failed'));
    }
  };

  for (const [type, handler] of [['pointerdown', press], ['pointerup', letGo], ['pointercancel', letGo], ['lostpointercapture', letGo]]) {
    button.addEventListener(type, handler);
  }
  button.addEventListener('pointerdown', (event) => { try { button.setPointerCapture?.(event.pointerId); } catch { /* not a live pointer */ } });
  // A keyboard holds it too: Space or Enter down records, up sends.
  button.addEventListener('keydown', (event) => { if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) press(event); });
  button.addEventListener('keyup', (event) => { if (event.key === ' ' || event.key === 'Enter') letGo(); });
  button.addEventListener('contextmenu', (event) => event.preventDefault());

  Promise.resolve(load()).then((answer) => {
    list = Array.isArray(answer?.speakers) ? answer.speakers : [];
    if (answer?.allowed === false) {
      say(t('access.ask_adult'));
      return;
    }
    if (!list.length) {
      say(t('speakerTalk.none'));
      return;
    }
    // This room's speaker to start with, where it is one; else the first.
    const here = w.roomSpeaker?.();
    picked.add(list.some((s) => s.entity_id === here) ? here : list[0].entity_id);
    button.disabled = false;
    paintPickers();
    say(t('speakerTalk.ready', { names: formatList(names()) }));
  }, () => say(t('speakerTalk.failed')));

  return {
    title: t('speakerTalk.title'),
    icon: 'speaker',
    sections: [pickers, chips([button]), note, hint],
    paint: () => {},
    destroy: () => {
      held = false;
      recording?.cancel();
      recording = null;
    },
  };
}
