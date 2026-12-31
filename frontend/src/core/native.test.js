import { afterEach, describe, expect, it, vi } from 'vitest';

import { _resetNative, BRIDGE_VERSION, capabilities, haptic, knownCapabilities, pickPhoto, share, unlockPin } from './native.js';

/** A pretend app around the page: answers each message as `answer` says. */
function appHost({ caps = null, answer = () => ({ ok: true }), hello = null } = {}) {
  const sent = [];
  const host = { navigator: {}, atob: globalThis.atob, File: globalThis.File };
  const app = {
    postMessage(raw) {
      const msg = JSON.parse(raw);
      sent.push(msg);
      const reply = msg.cmd === 'hello' ? hello : answer(msg);
      if (reply) queueMicrotask(() => host.__homeframeNative({ id: msg.id, ...reply }));
    },
  };
  if (caps) app.capabilities = caps;
  host.HomeframeApp = app;
  return { host, sent };
}

afterEach(() => _resetNative());

describe('the native bridge (core/native.js)', () => {
  it('is nothing in a plain browser: no capabilities, no buzz, the page shares the web way', async () => {
    const shared = vi.fn().mockResolvedValue(undefined);
    const host = { navigator: { share: shared } };
    expect((await capabilities(host)).size).toBe(0);
    haptic('light', host);
    expect(await share({ url: 'https://x' }, host)).toBe(true);
    expect(shared).toHaveBeenCalledWith({ title: '', text: '', url: 'https://x' });
    expect(await unlockPin('Unlock', host)).toBeNull();
  });

  it('reads what an iPhone app says it can do, and sends versioned messages', async () => {
    const { host, sent } = appHost({ caps: ['haptic', 'share'] });
    expect([...(await capabilities(host))]).toEqual(['haptic', 'share']);
    expect(knownCapabilities(host).has('haptic')).toBe(true);
    haptic('medium', host);
    expect(sent[0]).toMatchObject({ v: BRIDGE_VERSION, cmd: 'haptic', args: { style: 'medium' } });
    expect(await share({ title: 'Song' }, host)).toBe(true);
    expect(sent[1]).toMatchObject({ cmd: 'share', args: { title: 'Song' } });
  });

  it('asks an Android app hello, and never sends what it did not say it can do', async () => {
    const { host, sent } = appHost({ hello: { ok: true, result: { capabilities: ['haptic'], mode: 'app' } } });
    expect([...(await capabilities(host))]).toEqual(['haptic']);
    expect(await unlockPin('Unlock', host)).toBeNull();
    expect(sent.map((m) => m.cmd)).toEqual(['hello']);
  });

  it('goes on without an app that does not answer hello (an older app)', async () => {
    vi.useFakeTimers();
    try {
      const { host } = appHost();
      const asked = capabilities(host);
      await vi.advanceTimersByTimeAsync(900);
      expect((await asked).size).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it('hands back a kept PIN only when the face or finger said yes', async () => {
    let yes = true;
    const { host } = appHost({ caps: ['biometric'], answer: () => (yes ? { ok: true, result: { secret: '1234' } } : { ok: false, error: 'cancelled' }) });
    expect(await unlockPin('Unlock the door', host)).toBe('1234');
    yes = false;
    expect(await unlockPin('Unlock the door', host)).toBeNull();
  });

  it('turns a picked photo into a File', async () => {
    const { host } = appHost({ caps: ['photo'], answer: () => ({ ok: true, result: { data: btoa('abc'), name: 'a.jpg', type: 'image/jpeg' } }) });
    const file = await pickPhoto(host);
    expect(file.name).toBe('a.jpg');
    expect(file.size).toBe(3);
  });
});
