// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { LONGEST_S, SHORTEST_MS, sendTalk, speakerTalkSheet } from './window-speaker-talk.js';

/* Push to talk to speakers (#313): pick speakers, hold and speak, let go and
 * it is sent. The recorder and the server are stand-ins: nothing records and
 * no speaker plays. */

const SPEAKERS = [
  { entity_id: 'media_player.kitchen_ma', name: 'Kitchen', room: 'Kitchen', music_assistant: true },
  { entity_id: 'media_player.attic', name: 'Attic', room: null, music_assistant: false },
];

function rig({ answer = { allowed: true, speakers: SPEAKERS }, here = null, sendImpl = null } = {}) {
  let clock = 1_000;
  const recorder = { stop: vi.fn(() => new Blob(['RIFF'])), cancel: vi.fn() };
  const record = vi.fn(async () => recorder);
  const send = sendImpl ?? vi.fn(async (to) => ({ played: to }));
  const built = speakerTalkSheet({ roomSpeaker: () => here }, {
    load: async () => answer, record, send, now: () => clock,
  });
  const root = document.createElement('div');
  root.append(...built.sections);
  document.body.append(root);
  const button = root.querySelector('.hd-win__talk');
  const note = () => root.querySelectorAll('.hd-sleep__now')[0].textContent;
  const pressed = () => [...root.querySelectorAll('.hd-win__chips')[0].querySelectorAll('[aria-pressed="true"]')].map((n) => n.textContent);
  return { built, root, button, note, pressed, record, recorder, send, tick: (ms) => { clock += ms; } };
}

const settle = async () => { for (let i = 0; i < 6; i += 1) await Promise.resolve(); };

afterEach(() => document.body.replaceChildren());

describe('push to talk to speakers', () => {
  it('starts on this room’s speaker, and a pick adds another', async () => {
    const r = rig({ here: 'media_player.attic' });
    await settle();
    expect(r.pressed()).toEqual(['Attic']);
    expect(r.button.disabled).toBe(false);
    r.root.querySelector('[aria-label="Kitchen, Kitchen"]').click();
    expect(r.pressed()).toEqual(['Kitchen', 'Attic']);
  });

  it('records while held and sends on letting go, to the speakers picked', async () => {
    const r = rig();
    await settle();
    r.button.dispatchEvent(new Event('pointerdown'));
    await settle();
    expect(r.record).toHaveBeenCalledWith({ maxSeconds: LONGEST_S });
    expect(r.button.getAttribute('aria-pressed')).toBe('true');
    r.tick(SHORTEST_MS + 1500);
    r.button.dispatchEvent(new Event('pointerup'));
    await settle();
    expect(r.recorder.stop).toHaveBeenCalled();
    expect(r.send).toHaveBeenCalledWith(['media_player.kitchen_ma'], expect.any(Blob));
    expect(r.note()).toContain('Playing on');
    expect(r.note()).toContain('Kitchen');
  });

  it('a tap sends nothing', async () => {
    const r = rig();
    await settle();
    r.button.dispatchEvent(new Event('pointerdown'));
    await settle();
    r.tick(100);
    r.button.dispatchEvent(new Event('pointerup'));
    await settle();
    expect(r.recorder.cancel).toHaveBeenCalled();
    expect(r.send).not.toHaveBeenCalled();
    expect(r.note()).toBe('Hold the button while you talk.');
  });

  it('a kid’s screen is told to ask an adult and offered no button', async () => {
    const r = rig({ answer: { allowed: false, speakers: [] } });
    await settle();
    expect(r.note()).toBe('Ask an adult');
    expect(r.button.disabled).toBe(true);
  });

  it('says why when the server refuses', async () => {
    const r = rig({ sendImpl: vi.fn(async () => { throw Object.assign(new Error('x'), { status: 503 }); }) });
    await settle();
    r.button.dispatchEvent(new Event('pointerdown'));
    await settle();
    r.tick(2000);
    r.button.dispatchEvent(new Event('pointerup'));
    await settle();
    expect(r.note()).toContain('reach Homeframe');
  });

  it('posts the WAV with the speakers in the address', async () => {
    const fetch = vi.fn(async () => ({ ok: true, json: async () => ({ played: ['media_player.attic'] }) }));
    const wav = new Blob(['RIFF']);
    expect(await sendTalk(['media_player.attic', 'media_player.kitchen_ma'], wav, fetch)).toEqual({ played: ['media_player.attic'] });
    const [url, init] = fetch.mock.calls[0];
    expect(String(url)).toContain('/api/speaker-talk?to=media_player.attic&to=media_player.kitchen_ma');
    expect(init.method).toBe('POST');
    expect(init.headers['Content-Type']).toBe('audio/wav');
    expect(init.body).toBe(wav);
  });
});
