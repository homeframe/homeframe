/** Admin API: what Homeframe does on its own (backend api/moments.py, docs/MOMENTS.md). */

import { request } from './http';

export interface MomentSettings {
  doorbell: boolean;
  doorbell_entities: string[];
  /** A doorbell's camera by its entity id; '' for the words alone. */
  doorbell_cameras: Record<string, string>;
  /** The speaker at a doorbell's door, by the doorbell's entity id; none: no quick replies. */
  doorbell_speakers: Record<string, string>;
  /** The text-to-speech entity that speaks to a media player at a door, by the doorbell's entity id; none: the first. */
  doorbell_tts?: Record<string, string>;
  /** What one tap on the ring's card says at the door, in order. */
  doorbell_replies: string[];
  doorbell_phones: boolean;
  /** With the door camera's picture, where their phone's service can carry it; unset: on. */
  doorbell_phone_picture?: boolean;
  dinner: boolean;
  dinner_text: string;
  guest_lights: boolean;
  guest_wifi: boolean;
  morning_wake: boolean;
  /** The first screen passed wakes when the bedroom's own stayed dark. */
  morning_wake_next: boolean;
  /** Minutes out of a motion-only bedroom that still count as a trip, not the day. */
  morning_trip_minutes: number;
  morning_kitchen: boolean;
  kitchen_room: string;
  morning_lights: boolean;
  /** When the lights the morning turned on go back off, in an empty room. */
  morning_lights_off: 'never' | 'end' | 'left';
  morning_lights_off_minutes: number;
  morning_lights_off_no_sensor: boolean;
}

export interface FoundDoorbell {
  entity_id: string;
  name: string;
  area: string | null;
  camera: string | null;
  speaker?: string | null;
  tts?: string | null;
  says: string;
}

export interface MomentsOverview {
  settings: MomentSettings;
  doorbells: FoundDoorbell[];
  doorbell_left_to_house: boolean;
  lights_left_to_house: { room: string; name: string }[];
  /** Rooms the morning lit and still tends: `at` (epoch seconds) is when each goes out, else `why` it waits. */
  lights_tending: {
    room: string;
    name: string;
    lights: number;
    at: number | null;
    why: 'settling' | 'never' | 'changed' | 'occupied' | 'no_sensor' | 'empty';
  }[];
  /** The guests' Wi-Fi (backend moments/wifi.py `admin_view`): never the password. */
  wifi: GuestWifiView | null;
  rooms: { id: string; name: string }[];
  /** Every screen, for ringing just one ("Try it"). */
  screens: { id: string; name: string }[];
  /** Every TV, for the Wi-Fi's "Where it shows" (a server from before #370 sends none). */
  tvs?: { id: string; name: string }[];
  /** The kitchen in use: the room chosen, else the one called Kitchen. */
  kitchen: string | null;
  cameras: string[];
  /** Each camera's name for people, by its value (a server from before has none). */
  camera_names?: Record<string, string>;
  /** What could speak at a door: media players and voice satellites. */
  speakers?: { entity_id: string; name: string }[];
  /** Whether Home Assistant has a text-to-speech (a media player needs one). */
  tts?: boolean;
  /** Home Assistant's text-to-speech entities, by id: the first speaks where none is chosen. */
  tts_entities?: { entity_id: string; name: string }[];
}

export interface DoorbellTest {
  /** How many screens and phones are ringing: 0 when all are asleep, busy or closed. */
  rang: number;
  screens: string[];
  camera: string | null;
  place: string;
  /** Each screen that did not ring, and why. */
  skipped: { screen: string; name: string; why: 'quiet' | 'busy' | 'no_page' | 'access' }[];
  /** The TVs told, by name (asked for with `tvs`); a server from before #299 sends none. */
  tvs?: string[];
}

export type WifiSecurity = 'WPA' | 'WEP' | 'nopass';
/** Who sees the password in words: not Kid or Guest screens, or every screen that shows the card. */
export type WifiWords = 'household' | 'everyone';
export interface GuestWifiView {
  ssid: string;
  security: WifiSecurity;
  has_password: boolean;
  /** The screens (panel ids) that show it besides every Guest screen. */
  screens: string[];
  words: WifiWords;
  /** A Home Assistant entity holding the password; '' for the typed one. */
  source_entity: string;
  /** The TVs (ids) whose Wi-Fi screen shows it (a server from before #370 sends none). */
  tvs?: string[];
  /** The network does not announce its name. */
  hidden?: boolean;
  /** Its feature (`guest_wifi`) is switched on. */
  on: boolean;
}
export interface GuestWifiBody {
  ssid: string;
  password?: string;
  security?: WifiSecurity;
  /** "This is the guest network": asked whenever the name changes. */
  guest_network?: boolean;
  screens?: string[];
  words?: WifiWords;
  source_entity?: string;
  tvs?: string[];
  hidden?: boolean;
}

/** A guest staying over (#410, backend api/guest_stay.py): which rooms offer the switch, and each stay. */
export interface GuestStayAdmin {
  offered: string[];
  rooms: { id: string; name: string }[];
  stays: { id: string; name: string; on: boolean; until: string | null }[];
}

export const momentsApi = {
  moments: () => request<MomentsOverview>('GET', '/api/moments'),
  guestStay: () => request<GuestStayAdmin>('GET', '/api/guest-stay/admin'),
  saveGuestStayRooms: (rooms: string[]) => request<GuestStayAdmin>('PUT', '/api/guest-stay/admin/rooms', { rooms }),
  saveMoments: (settings: MomentSettings) => request<MomentsOverview>('PUT', '/api/moments/settings', settings),
  /** "Try it": the doorbell's ring, marked as a test (never a missed call). */
  testDoorbell: (body: { silent: boolean; screen?: string; tvs: boolean; anyway?: boolean }) =>
    request<DoorbellTest>('POST', '/api/moments/doorbell/test', body),
  /**
   * "Try the speaker": one short line at a door's speaker, as a quick reply is said.
   * `code` when it was not: `no_tts` (a media player, and no text-to-speech) or `failed`.
   */
  /** A goal's try on Home (api/admin_test.py `test_goal`): something real on the open screens now. */
  tryGoal: (goal: 'kids' | 'calendar' | 'music' | 'cameras' | 'photos' | 'tv') =>
    request<{ goal: string; screens: string[]; tvs: string[] }>('POST', `/api/admin/test/goal/${goal}`),
  testDoorbellSpeaker: (body: { speaker: string; tts?: string; words?: string }) =>
    request<{ ok: boolean; code: 'no_tts' | 'failed' | null; said: string }>(
      'POST', '/api/moments/doorbell/speaker-test', body,
    ),
  takeDoorbellBack: () => request<MomentsOverview>('POST', '/api/moments/doorbell/take-back'),
  takeLightsBack: (room: string) =>
    request<MomentsOverview>('POST', `/api/moments/lights/${encodeURIComponent(room)}/take-back`),
  /** `password` undefined keeps the one kept; '' removes it. An empty `ssid` forgets it all. */
  saveWifi: (body: GuestWifiBody) =>
    request<MomentsOverview>('PUT', '/api/moments/wifi', body),
};
