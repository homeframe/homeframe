/**
 * The address a screen should open, for the words and settings the admin
 * hands to a device ("open http://…/pair", an e-ink display's server).
 *
 * Opened directly, that is this page's own origin. Opened inside Home
 * Assistant (ingress, lib/base.ts), the page's origin is Home Assistant's, which
 * a screen cannot use, so the server says its own address on the home network
 * (`GET /api/server/address`). So it does when the admin is opened as
 * localhost (#387): on the screen, localhost is the screen itself. Where the
 * server cannot tell its network address either, the origin stays a loopback
 * one, and `isLoopback` (lib/loopback.ts) says the words must ask for the address instead.
 */
import { useEffect, useState } from 'react';

import { request } from '../api/http';
import { basePath } from './base';
import { isLoopbackHost } from './loopback';

let asked: Promise<string> | null = null;

export function serverOrigin(): Promise<string> {
  // Read now: the answer may come after the page is gone.
  const { hostname, origin } = window.location;
  if (!basePath() && !isLoopbackHost(hostname)) return Promise.resolve(origin);
  asked ??= request<{ origin: string | null }>('GET', '/api/server/address')
    .then((answer) => answer.origin ?? origin)
    .catch(() => origin);
  return asked;
}

export function useServerOrigin(): string {
  const [origin, setOrigin] = useState(window.location.origin);
  useEffect(() => {
    let live = true;
    void serverOrigin().then((value) => {
      if (live) setOrigin(value);
    });
    return () => {
      live = false;
    };
  }, []);
  return origin;
}
