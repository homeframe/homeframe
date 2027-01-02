import { afterEach, describe, expect, it, vi } from 'vitest';

import { _resetNative, BRIDGE_VERSION, capabilities, haptic, keptPin, knownCapabilities, pickPhoto, pinAnswered, share, unlockPin } from './native.js';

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

  it('takes a slow phone\'s late hello for what comes after', async () => {
    vi.useFakeTimers();
    try {
      const { host, sent } = appHost();
      const asked = capabilities(host);
      await vi.advanceTimersByTimeAsync(900);
      expect((await asked).size).toBe(0);
      host.__homeframeNative({ id: 99, ok: true, result: { capabilities: ['share'] } });
      expect(knownCapabilities(host).size).toBe(0);
      host.__homeframeNative({ id: sent[0].id, ok: true, result: { capabilities: ['sendPhoto'] } });
      expect(knownCapabilities(host).has('sendPhoto')).toBe(true);
    } finally {
      vi.useRealTimers();
    }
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

  it('offers and hands back a kept PIN only as the app answers', async () => {
    let yes = true;
    const { host, sent } = appHost({
      caps: ['biometric'],
      answer: (msg) => (msg.args.action === 'status' ? { ok: true, result: { kept: yes, label: 'Use Face ID' } }
        : yes ? { ok: true, result: { secret: '1234' } } : { ok: false, error: 'cancelled' }),
    });
    expect(await keptPin(host)).toEqual({ label: 'Use Face ID' });
    expect(await unlockPin('Unlock the door', host)).toBe('1234');
    expect(sent.at(-1)).toMatchObject({ cmd: 'biometric', args: { action: 'unlock', reason: 'Unlock the door' } });
    yes = false;
    expect(await keptPin(host)).toBeNull();
    expect(await unlockPin('Unlock the door', host)).toBeNull();
    expect(await keptPin({ navigator: {} })).toBeNull();
  });

  it('tells the app of a PIN of their own that was right, and of a kept one that is wrong now', async () => {
    const { host, sent } = appHost({
      caps: ['biometric'], answer: (msg) => ({ ok: true, result: msg.args.action === 'unlock' ? { secret: '1234' } : null }),
    });
    const told = () => sent.map((m) => m.args).filter((a) => a.action !== 'unlock');
    // Somebody else's PIN (no mark), and a typed one that was wrong: nothing.
    await pinAnswered('9999', {}, host);
    await pinAnswered('9999', { code: 'pin_wrong' }, host);
    expect(told()).toEqual([]);
    await pinAnswered('2468', { ownPin: 'mark-1' }, host);
    expect(told()).toEqual([{ action: 'offer', secret: '2468', mark: 'mark-1' }]);
    // The kept one: right is nothing new, locked out is not the PIN's fault, wrong is the end of it.
    await unlockPin('x', host);
    await pinAnswered('1234', { ownPin: 'mark-1' }, host);
    await unlockPin('x', host);
    await pinAnswered('1234', { code: 'pin_locked' }, host);
    expect(told()).toHaveLength(1);
    await unlockPin('x', host);
    await pinAnswered('1234', { code: 'pin_wrong' }, host);
    expect(told().at(-1)).toEqual({ action: 'forget' });
  });

  it('turns a picked photo into a File', async () => {
    const { host } = appHost({ caps: ['photo'], answer: () => ({ ok: true, result: { data: btoa('abc'), name: 'a.jpg', type: 'image/jpeg' } }) });
    const file = await pickPhoto(host);
    expect(file.name).toBe('a.jpg');
    expect(file.size).toBe(3);
  });
});
