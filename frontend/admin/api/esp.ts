/** Admin API: small ESP32 touchscreens as room screens (backend api/esp_screens.py, #58). */

import { ApiError, request } from './http';
import { withBase } from '../lib/base';

export interface EspBoard {
  id: string;
  name: string;
  width: number;
  height: number;
  note: string;
  /** How it can be mounted, in degrees: 0, or 180 for upside down. */
  rotations: number[];
  /** Where its pins came from. */
  sources: { title: string; url: string }[];
}

export interface EspScreen {
  id: string;
  name: string;
  kind: 'esp';
  model: string;
  model_name: string;
  width: number;
  height: number;
  room_id: string | null;
  board_id: string | null;
  locale: string | null;
  /** How it is mounted: 0, or 180 for upside down. */
  rotation: number;
  has_key: boolean;
  last_seen: string | null;
  firmware: string | null;
  rssi: number | null;
  /** The backlight in percent: in use, left alone by day, in use at night. */
  light_day: number;
  light_idle: number;
  light_night: number;
  /** Seconds without a touch before it dims by day and goes dark at night. */
  idle_seconds: number;
  /** What its installed config takes (#398): `none` has never checked in, `older`
   *  takes every change only by an install, `current` takes them while it runs. */
  config: 'none' | 'older' | 'current';
  /** Why installing its config again would bring something; empty when it would not. */
  needs_install: EspInstallReason[];
}

export type EspInstallReason = 'old' | 'version' | 'mounted' | 'letters' | 'home_assistant' | 'time_zone';

export interface EspSettings {
  /** '' is no room. */
  room_id: string;
  /** '' is the house's language. */
  locale: string;
  rotation: number;
  light_day: number;
  light_idle: number;
  light_night: number;
  idle_seconds: number;
}

export interface EspListing {
  screens: EspScreen[];
  boards: EspBoard[];
  /** False in a house without Home Assistant: a screen there has no buttons. */
  home_assistant: boolean;
  /** The ESPHome version the configs are checked with. */
  esphome_version: string;
}

/** What a config puts on the screen. */
export interface EspSummary {
  home_assistant: boolean;
  controls: boolean;
  lights: number;
  light_tiles: string[];
  scenes: string[];
  climate: string | null;
  media: string | null;
  /** A right-to-left house: the screen's own few words are in English. */
}

/** What adding a screen (or a new key) answers: the keys, said once. */
export interface EspKeyed {
  screen: EspScreen;
  key: string;
  secrets: string;
  yaml: string;
  summary: EspSummary;
}

const path = (id: string) => `/api/esp/screens/${encodeURIComponent(id)}`;

/** The address the config downloads from: the admin session's cookie authorizes it. */
export function espConfigUrl(id: string, server: string): string {
  return withBase(`${path(id)}/config.yaml?server=${encodeURIComponent(server)}`);
}

export const espApi = {
  espScreens: () => request<EspListing>('GET', '/api/esp/screens'),
  addEspScreen: (body: { name: string; model: string; server: string; room_id?: string }) =>
    request<EspKeyed>('POST', '/api/esp/screens', body),
  patchEspScreen: (id: string, { room_id, ...rest }: EspSettings) =>
    request<{ screen: EspScreen }>('PATCH', path(id), {
      ...(room_id ? { room_id } : { clear_room: true }),
      ...rest,
    }),
  deleteEspScreen: (id: string) => request<{ deleted: string }>('DELETE', path(id)),
  newEspKey: (id: string, server: string) =>
    request<EspKeyed>('POST', `${path(id)}/key`, undefined, { server }),
  espConfig: async (id: string, server: string): Promise<string> => {
    const response = await fetch(new URL(espConfigUrl(id, server), window.location.origin), { credentials: 'same-origin' });
    if (!response.ok) throw new ApiError(`${response.status} ${response.statusText}`, response.status);
    return response.text();
  },
};
