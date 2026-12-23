// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ANSWER_TIMEOUT_MS, CONFIG_TIMEOUT_MS, openHaWebRTC } from './ha-webrtc.js';

/** A socket the test plays the server's side of. */
function fakeSocket() {
  const sockets = [];
  class Socket {
    constructor(url) {
      this.url = url;
      this.sent = [];
      this.closed = false;
      sockets.push(this);
    }
    send(text) { this.sent.push(JSON.parse(text)); }
    close() { this.closed = true; }
    say(message) { this.onmessage?.({ data: JSON.stringify(message) }); }
  }
  return { Socket, sockets };
}

const CONFIG = { type: 'config', iceServers: [{ urls: ['stun:stun.example.org:3478'] }], two_way_audio: true };

afterEach(() => vi.useRealTimers());

describe('a call to a Home Assistant camera through the server', () => {
  it('hears the config, offers, gets the answer and trades candidates, then closes', async () => {
    const { Socket, sockets } = fakeSocket();
    const opening = openHaWebRTC('camera.front_door', { Socket });
    const [socket] = sockets;
    expect(socket.url).toContain('/api/ha-camera/webrtc?stream=camera.front_door');
    socket.say(CONFIG);
    const session = await opening;
    expect(session.iceServers).toEqual(CONFIG.iceServers);
    expect(session.twoWayAudio).toBe(true);
    expect(session.dataChannel).toBeNull();

    const answering = session.offer('v=0 offer');
    expect(socket.sent).toEqual([{ type: 'offer', sdp: 'v=0 offer' }]);
    // A candidate before anyone listens is kept for when someone does.
    socket.say({ type: 'candidate', candidate: { candidate: 'candidate:1', sdpMid: '0' } });
    socket.say({ type: 'answer', sdp: 'v=0 answer' });
    expect(await answering).toEqual({ type: 'answer', sdp: 'v=0 answer' });
    const heard = [];
    session.onCandidate = (c) => heard.push(c);
    socket.say({ type: 'candidate', candidate: { candidate: 'candidate:2', sdpMLineIndex: 1 } });
    expect(heard.map((c) => c.candidate)).toEqual(['candidate:1', 'candidate:2']);

    session.candidate({ candidate: 'candidate:9', sdpMid: '0', sdpMLineIndex: 0 });
    session.candidate({ candidate: '' });
    expect(socket.sent[1]).toEqual({ type: 'candidate', candidate: { candidate: 'candidate:9', sdpMid: '0', sdpMLineIndex: 0 } });
    expect(socket.sent).toHaveLength(2);

    const ended = vi.fn();
    session.onEnd = ended;
    session.close();
    expect(socket.closed).toBe(true);
    socket.onclose?.();
    // Our own hang-up is not the call dying.
    expect(ended).not.toHaveBeenCalled();
  });

  it('a camera with no WebRTC at Home Assistant is said by its code, at once', async () => {
    const { Socket, sockets } = fakeSocket();
    const opening = openHaWebRTC('camera.porch', { Socket });
    sockets[0].say({ type: 'error', code: 'no_webrtc' });
    await expect(opening).rejects.toMatchObject({ code: 'no_webrtc' });
    expect(sockets[0].closed).toBe(true);
  });

  it('a refused offer rejects the offer; the call dying later says so once', async () => {
    const { Socket, sockets } = fakeSocket();
    const opening = openHaWebRTC('camera.front_door', { Socket });
    sockets[0].say(CONFIG);
    const session = await opening;
    const answering = session.offer('v=0');
    sockets[0].say({ type: 'error', code: 'no_talk' });
    await expect(answering).rejects.toMatchObject({ code: 'no_talk' });

    const again = openHaWebRTC('camera.front_door', { Socket });
    sockets[1].say(CONFIG);
    const live = await again;
    const ending = live.offer('v=0');
    sockets[1].say({ type: 'answer', sdp: 'v=0 a' });
    await ending;
    const ended = vi.fn();
    live.onEnd = ended;
    sockets[1].onclose();
    sockets[1].onclose();
    expect(ended).toHaveBeenCalledOnce();
    expect(ended.mock.calls[0][0]).toMatchObject({ code: 'closed' });
  });

  it('a server that says nothing, or never answers, is given up on', async () => {
    vi.useFakeTimers();
    const { Socket, sockets } = fakeSocket();
    const silent = openHaWebRTC('camera.front_door', { Socket });
    const silentFailed = expect(silent).rejects.toMatchObject({ code: 'timeout' });
    vi.advanceTimersByTime(CONFIG_TIMEOUT_MS + 1);
    await silentFailed;

    const opening = openHaWebRTC('camera.front_door', { Socket });
    sockets[1].say(CONFIG);
    const session = await opening;
    const answering = session.offer('v=0');
    const answerFailed = expect(answering).rejects.toMatchObject({ code: 'timeout' });
    vi.advanceTimersByTime(ANSWER_TIMEOUT_MS + 1);
    await answerFailed;
    expect(sockets[1].closed).toBe(true);
  });
});
