import { afterEach, describe, expect, it, vi } from 'vitest';

import { HALF_TAIL_MS, HELD_CHUNKS, SUSTAIN_CHUNKS } from './mic-gate.js';
import { createRealtimeVoice, END_GRACE_MS, hostMic, PLAY_RATE, startRealtime } from './realtime-voice.js';

/** A page with a pretend socket, speaker and microphone. */
function world() {
  const sockets = [];
  const nodes = [];
  const states = [];
  const speakers = [];
  let feed = null;
  class Socket {
    constructor(url) { this.url = url; this.readyState = 0; this.sent = []; sockets.push(this); }
    send(data) { this.sent.push(data); }
    close() { this.readyState = 3; this.closed = true; }
    open() { this.readyState = 1; this.onopen?.(); }
    hear(data) { this.onmessage?.({ data }); }
  }
  class Speaker {
    constructor(options) { this.rate = options.sampleRate; this.currentTime = 0; this.destination = {}; speakers.push(this); }
    createBuffer(_c, length, rate) {
      return { duration: length / rate, copyToChannel() {} };
    }
    createBufferSource() {
      const node = { started: null, stopped: false, connect() {}, start(at) { node.started = at; }, stop() { node.stopped = true; } };
      nodes.push(node);
      return node;
    }
    close() { this.closed = true; }
  }
  const win = Object.assign(new EventTarget(), {
    location: { protocol: 'https:', host: 'screen.example' },
    WebSocket: Socket,
    AudioContext: Speaker,
    CustomEvent,
    setTimeout: (fn, ms) => setTimeout(fn, ms),
    clearTimeout: (id) => clearTimeout(id),
  });
  win.addEventListener('homeframe-voice', (e) => states.push(e.detail));
  const mic = vi.fn(async (_win, onChunk) => {
    feed = onChunk;
    return { close: vi.fn() };
  });
  return { win, sockets, nodes, states, speakers, mic, speak: (chunk) => feed(chunk) };
}

const pcm = (samples, value = 0) => new Int16Array(samples).fill(value);
const b64 = (samples) => Buffer.from(new Int16Array(samples).buffer).toString('base64');
const flush = () => new Promise((r) => setTimeout(r, 0));

describe('realtime voice on a wall screen', () => {
  afterEach(() => vi.useRealTimers());

  it('listens, sends what was said first once open, plays the answer and stops it when talked over', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    const [socket] = w.sockets;
    expect(socket.url).toBe('wss://screen.example/api/voice/realtime/session');
    expect(w.states.at(-1)).toEqual({ state: 'listening', source: 'realtime' });
    // Spoken before the socket opened: kept, then sent first.
    w.speak(pcm(1024, 5000));
    expect(socket.sent).toEqual([]);
    socket.open();
    expect(socket.sent).toHaveLength(1);
    w.speak(pcm(1024));
    expect(socket.sent).toHaveLength(2);
    expect(socket.sent[1].byteLength).toBe(2048);
    // The answer: 24 kHz, played back to back.
    socket.hear(JSON.stringify({ type: 'said', text: 'The kitchen light is on.' }));
    socket.hear(pcm(2400, 100).buffer);
    socket.hear(pcm(2400, 100).buffer);
    expect(w.states.at(-1).state).toBe('replying');
    expect(w.nodes).toHaveLength(2);
    expect(w.nodes[1].started).toBeCloseTo(w.nodes[0].started + 2400 / PLAY_RATE);
    // Talked over: everything stops at once, and it listens again.
    socket.hear(JSON.stringify({ type: 'interrupt' }));
    expect(w.nodes.every((n) => n.stopped)).toBe(true);
    expect(w.states.at(-1)).toEqual({ state: 'listening', source: 'realtime' });
    // A second wake word while it talks starts nothing new.
    await voice.start();
    expect(w.sockets).toHaveLength(1);
    voice.stop();
    expect(socket.closed).toBe(true);
    expect(w.states.at(-1).state).toBe('idle');
  });

  it('ends after a quiet spell, and says bye', async () => {
    vi.useFakeTimers();
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic, quietMs: 1000 });
    await voice.start();
    w.sockets[0].open();
    vi.advanceTimersByTime(1100);
    expect(w.sockets[0].sent.at(-1)).toBe(JSON.stringify({ type: 'bye' }));
    expect(voice.active).toBe(false);
    expect(w.states.at(-1).state).toBe('idle');
  });

  it('steps aside when the server refuses (it has handed the request to Home Assistant)', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    w.sockets[0].onclose({ code: 4409 });
    expect(voice.active).toBe(false);
    expect(w.states.at(-1).state).toBe('idle');
  });

  it('asks the server to hand back when the page has no microphone', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: async () => { throw new Error('NotAllowedError'); } });
    await voice.start();
    w.sockets[0].open();
    expect(w.sockets[0].sent).toEqual([JSON.stringify({ type: 'handback' })]);
    expect(voice.active).toBe(false);
  });

  it('starts only on the agent\'s word', async () => {
    const w = world();
    expect(startRealtime({ action: 'other' }, { win: w.win })).toBeNull();
    await flush();
    expect(w.sockets).toHaveLength(0);
  });
});

describe('talking over an answer, decided on the screen', () => {
  it('stops the answer and tells the server, whatever the provider noticed', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    const [socket] = w.sockets;
    socket.open();
    socket.hear(pcm(2400, 100).buffer);
    socket.hear(pcm(2400, 100).buffer);
    expect(w.states.at(-1).state).toBe('replying');
    // The answer's echo, quieter than speech over it: nothing happens.
    for (let i = 0; i < 5; i += 1) w.speak(pcm(1024, 2000));
    expect(w.nodes.some((n) => n.stopped)).toBe(false);
    // Somebody talks over it, for a third of a second.
    for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) w.speak(pcm(1024, 9000));
    expect(w.nodes.every((n) => n.stopped)).toBe(true);
    expect(socket.sent.some((m) => typeof m === 'string' && JSON.parse(m).type === 'stop')).toBe(true);
    expect(w.states.at(-1)).toEqual({ state: 'listening', source: 'realtime' });
    // The old answer's last pieces still on the way are not played.
    socket.hear(pcm(2400, 100).buffer);
    expect(w.nodes).toHaveLength(2);
    // Once the provider says it ended, the next answer plays.
    socket.hear(JSON.stringify({ type: 'done' }));
    socket.hear(pcm(2400, 100).buffer);
    expect(w.nodes).toHaveLength(3);
    voice.stop();
  });
});

describe('what was heard of an answer, for the provider\'s history (#325)', () => {
  const stops = (socket) => socket.sent.filter((m) => typeof m === 'string' && JSON.parse(m).type === 'stop')
    .map((m) => JSON.parse(m));

  it('talked over: the stop says how much of the answer came out of the speaker', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    const [socket] = w.sockets;
    socket.open();
    const [speaker] = w.speakers;
    speaker.outputLatency = 0.1;
    speaker.currentTime = 1;
    // Two pieces of 0.1 s from 1.05 s on; heard to 1.3 s less 0.1 s of the speaker's delay.
    socket.hear(pcm(2400, 100).buffer);
    socket.hear(pcm(2400, 100).buffer);
    speaker.currentTime = 1.3;
    for (let i = 0; i < 5; i += 1) w.speak(pcm(1024, 2000));
    for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) w.speak(pcm(1024, 9000));
    expect(stops(socket)).toEqual([{ type: 'stop', played_ms: 150 }]);
    voice.stop();
  });

  it('the provider heard it first: the screen still says what it played', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    const [socket] = w.sockets;
    socket.open();
    const [speaker] = w.speakers;
    speaker.currentTime = 1;
    socket.hear(pcm(4800, 100).buffer);
    speaker.currentTime = 1.1;
    socket.hear(JSON.stringify({ type: 'interrupt' }));
    expect(stops(socket)).toEqual([{ type: 'stop', played_ms: 50 }]);
    // Nothing playing: an interrupt has nothing to stop and says nothing.
    socket.hear(JSON.stringify({ type: 'interrupt' }));
    expect(stops(socket)).toHaveLength(1);
    voice.stop();
  });

  it('counts the answer it stopped in, not the one before', async () => {
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start();
    const [socket] = w.sockets;
    socket.open();
    const [speaker] = w.speakers;
    speaker.currentTime = 1;
    socket.hear(pcm(2400, 100).buffer);
    socket.hear(JSON.stringify({ type: 'done' }));
    // Still playing the end of it after `done`: it is the same answer.
    speaker.currentTime = 1.1;
    socket.hear(JSON.stringify({ type: 'interrupt' }));
    expect(stops(socket).at(-1).played_ms).toBe(50);
    socket.hear(JSON.stringify({ type: 'done' }));
    // The next answer: counted from its own start.
    speaker.currentTime = 2;
    socket.hear(pcm(4800, 100).buffer);
    speaker.currentTime = 2.15;
    socket.hear(JSON.stringify({ type: 'interrupt' }));
    expect(stops(socket).at(-1).played_ms).toBe(100);
    voice.stop();
  });
});

describe('the follow-up setting, the same as Home Assistant\'s pipeline', () => {
  afterEach(() => vi.useRealTimers());

  async function answered(followUp, text) {
    vi.useFakeTimers();
    const w = world();
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic, quietMs: 8000 });
    await voice.start();
    const [socket] = w.sockets;
    socket.open();
    socket.hear(JSON.stringify({ type: 'hello', follow_up: followUp }));
    socket.hear(JSON.stringify({ type: 'said', text }));
    socket.hear(pcm(2400, 100).buffer);
    socket.hear(JSON.stringify({ type: 'done' }));
    w.nodes.forEach((n) => n.onended?.());
    return { w, voice, socket };
  }

  it('asked: an answer that asks nothing back ends the conversation', async () => {
    const { voice, socket } = await answered('asked', 'The kitchen light is on.');
    vi.advanceTimersByTime(2000);
    expect(socket.sent.at(-1)).toBe(JSON.stringify({ type: 'bye' }));
    expect(voice.active).toBe(false);
  });

  it('asked: a question keeps listening for the follow-up window', async () => {
    const { voice } = await answered('asked', 'Which light, the main one or the lamp?');
    vi.advanceTimersByTime(2000);
    expect(voice.active).toBe(true);
    voice.stop();
  });

  it('always: every answer keeps listening', async () => {
    const { voice } = await answered('always', 'The kitchen light is on.');
    vi.advanceTimersByTime(2000);
    expect(voice.active).toBe(true);
    voice.stop();
  });
});

describe('realtime voice in the Homeframe app (the app\'s microphone)', () => {

  it('hostMic decodes the app\'s chunks, says 1, and is gone once closed', async () => {
    const win = { atob: (t) => Buffer.from(t, 'base64').toString('binary') };
    const heard = [];
    const mic = await hostMic(win, (c) => heard.push(Array.from(c)));
    expect(mic.echoCancelled).toBe(false);
    expect(win.__hfMic([b64([1, -2, 32767]), b64([-32768])])).toBe(1);
    expect(heard).toEqual([[1, -2, 32767], [-32768]]);
    mic.close();
    expect(win.__hfMic).toBeNull();
  });

  it('opens the app\'s microphone for mic: host and, without echo cancellation, never sends the answer\'s sound', async () => {
    const w = world();
    w.win.atob = (t) => Buffer.from(t, 'base64').toString('binary');
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic });
    await voice.start({ action: 'start', source: 'tablet', mic: 'host' });
    expect(w.mic).not.toHaveBeenCalled();
    const [socket] = w.sockets;
    socket.open();
    expect(w.win.__hfMic([b64(new Array(1024).fill(0))])).toBe(1);
    expect(socket.sent).toHaveLength(1);
    // An answer plays: its echo, however loud, is never sent and never talks over it.
    socket.hear(pcm(24000, 100).buffer);
    for (let i = 0; i < 20; i += 1) w.win.__hfMic([b64(new Array(1024).fill(20000))]);
    expect(socket.sent).toHaveLength(1);
    expect(w.nodes.some((n) => n.stopped)).toBe(false);
    voice.stop();
    expect(w.win.__hfMic).toBeNull();
  });

  it('with the app\'s echo cancellation (aec), talking over the answer stops it and sends the held sound', async () => {
    let now = 0;
    const w = world();
    w.win.atob = (t) => Buffer.from(t, 'base64').toString('binary');
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic, clock: () => now });
    await voice.start({ action: 'start', source: 'tablet', mic: 'host', aec: true });
    const [socket] = w.sockets;
    socket.open();
    const say = (level) => { w.win.__hfMic([b64(new Array(1024).fill(level))]); now += 64; };
    socket.hear(pcm(24000, 100).buffer);
    for (let i = 0; i < HELD_CHUNKS; i += 1) say(800);
    expect(socket.sent).toHaveLength(0);
    for (let i = 0; i < SUSTAIN_CHUNKS; i += 1) say(20000);
    const stop = socket.sent.findIndex((m) => typeof m === 'string' && JSON.parse(m).type === 'stop');
    expect(stop).toBe(0);
    expect(w.nodes.every((n) => n.stopped)).toBe(true);
    // Still talking once the speaker is quiet: the held sound goes up.
    now += 200;
    say(9000);
    expect(socket.sent.length - stop - 1).toBeGreaterThan(SUSTAIN_CHUNKS);
    voice.stop();
  });
});

describe('follow-up listening waits for the answer to finish on this speaker', () => {
  afterEach(() => vi.useRealTimers());

  it('asked: the echo just after the answer neither goes up nor keeps the conversation going', async () => {
    vi.useFakeTimers();
    let now = 0;
    const w = world();
    w.win.atob = (t) => Buffer.from(t, 'base64').toString('binary');
    const voice = createRealtimeVoice({ win: w.win, mic: w.mic, quietMs: 8000, clock: () => now });
    await voice.start({ action: 'start', source: 'tablet', mic: 'host' });
    const [socket] = w.sockets;
    socket.open();
    const say = (level) => { w.win.__hfMic([b64(new Array(1024).fill(level))]); now += 64; };
    socket.hear(JSON.stringify({ type: 'hello', follow_up: 'asked' }));
    socket.hear(JSON.stringify({ type: 'said', text: 'Lights on.' }));
    socket.hear(pcm(2400, 100).buffer);
    // The server is done long before the speaker is.
    socket.hear(JSON.stringify({ type: 'done' }));
    expect(w.states.at(-1).state).toBe('replying');
    say(9000);
    // The answer finished on the speaker; its echo, and the app's delay, after it.
    w.nodes.forEach((n) => n.onended?.());
    w.speakers[0].currentTime = 1;
    say(9000);
    expect(socket.sent).toHaveLength(0);
    vi.advanceTimersByTime(HALF_TAIL_MS + END_GRACE_MS + 400);
    expect(socket.sent.at(-1)).toBe(JSON.stringify({ type: 'bye' }));
    expect(voice.active).toBe(false);
  });
});
