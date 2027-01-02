/** Admin API: Home Assistant and the service connections (HA, MQTT, Frigate, Overseerr, Immich, Synology Photos, Mealie, Tunarr, Homedocs, HDHomeRun, Music, access). */

import type { EntityInfo, AreaInfo, FrigateCamera } from '../types';
import { ifRevision, request } from './http';

export const haApi = {
  // --- home assistant ---------------------------------------------------
  haStatus: () => request<HaStatus>('GET', '/api/ha/status'),
  searchEntities: (query: {
    q?: string;
    domain?: string[];
    area_id?: string;
    device_class?: string;
    limit?: number;
    /** Where the page starts in the whole match list (#383); a server before it ignores it and says no `offset`. */
    offset?: number;
    /** Only these entities (a closed picker naming its choice); a server before it ignores it. */
    ids?: string[];
  }) => request<{ total: number; offset?: number; entities: EntityInfo[]; unlisted?: string[] }>('GET', '/api/ha/entities', undefined, query),
  listAreas: () => request<{ areas: AreaInfo[] }>('GET', '/api/ha/areas'),
  listDomains: () => request<{ domains: string[] }>('GET', '/api/ha/domains'),
  /** Each group's direct members (a member may be a group with its own entry). */
  listHaGroups: () => request<{ groups: Record<string, string[]> }>('GET', '/api/ha/groups'),
  /** Where each device is used (#359): the boards, rules, alerts and screens that name it. */
  deviceUses: (entityId?: string) =>
    request<{ uses: Record<string, DeviceUse[]> }>('GET', '/api/ha/uses', undefined, entityId ? { entity_id: entityId } : undefined),
};

/** One place a device is named (backend core/device_uses.py). */
export interface DeviceUse {
  kind: 'board' | 'rule' | 'alert' | 'screen';
  id: string;
  name: string;
  /** A board: the tile's label, or `settings`. A rule: `trigger`, `conditions` or `action`.
   *  An alert: `listed` or `kind`. A screen: `night`, `wake` or `brightness`. */
  where: string;
  /** Where it is changed in the admin. */
  href: string;
}

export const connectionsApi = {
  // --- connections (the setup wizard) -----------------------------------
  /**
   * FR-HA-8: find Home Assistant on the LAN so the operator does not have to
   * know its address. Advisory — the URL field is always there, because a
   * container on a bridge network hears no multicast at all.
   */
  discoverHa: () => request<{ instances: DiscoveredHa[] }>('GET', '/api/setup/ha/discover'),
  /**
   * Always asks for the summary too: the areas and people HA has are the
   * evidence the token reaches *this* house, and they cost one more frame.
   */
  testHa: (base_url: string, token: string) =>
    request<HaTestResult>('POST', '/api/setup/ha/test', { base_url, token, summary: true }),
  saveHa: (base_url: string, token: string) =>
    request<{ ok: boolean; ha_version?: string }>('POST', '/api/setup/ha', { base_url, token }),

  getHaConnection: () => request<HaConnection>('GET', '/api/setup/ha'),
  /** Sign in with Home Assistant: where to send the browser; it comes back to `back`. */
  startHaSignIn: (base_url: string, back: 'guide' | 'settings') =>
    request<{ ok: true; authorize_url: string } | ({ ok: false } & Pick<HaTestResult, 'reason'>)>('POST', '/api/setup/ha/oauth/start', { base_url, back }),
  /** Clears the stored address and token and stops the socket. */
  forgetHa: () => request<{ ok: boolean }>('DELETE', '/api/setup/ha'),
};

export const serviceConnectionsApi = {
  getMqtt: () => request<MqttStatus>('GET', '/api/setup/mqtt'),
  /**
   * `connected` is the answer, not `ok`.
   *
   * The endpoint saves and then starts the connection, so it reports success
   * for a broker that will never answer — which is precisely the "it says
   * saved and nothing works" state this screen exists to prevent.
   */
  saveMqtt: (body: {
    host: string; port?: number; username?: string; password?: string; tls?: boolean; prefix?: string;
  }) => request<{ ok: boolean; connected: boolean }>('POST', '/api/setup/mqtt', body),
  /** Clears the broker connection and stops publishing panels as devices. */
  forgetMqtt: () => request<{ ok: boolean }>('DELETE', '/api/setup/mqtt'),

  // --- the house's own Home Assistant scripts (backend ha/hooks.py) -----
  getHaHooks: () => request<HaHooks>('GET', '/api/setup/ha-hooks'),
  saveHaHooks: (scripts: Record<string, string>, revision?: number) =>
    request<HaHooks>('PUT', '/api/setup/ha-hooks', { scripts }, ifRevision(revision)),

  // --- API tokens (Home Assistant's Homeframe integration) ---------------
  listApiTokens: () => request<{ tokens: ApiToken[] }>('GET', '/api/integration/tokens'),
  /** The answer carries `token` — the only time it is ever sent. */
  createApiToken: (name: string) =>
    request<ApiToken & { token: string }>('POST', '/api/integration/tokens', { name }),
  revokeApiToken: (id: string) => request<{ ok: boolean }>('DELETE', `/api/integration/tokens/${encodeURIComponent(id)}`),

  getFrigate: () => request<FrigateStatus>('GET', '/api/frigate/config'),
  /**
   * No username and password keeps the stored login; `clear_credentials` removes it.
   * go2rtc's RTSP login: absent keeps it, both '' clears it, a username alone keeps
   * the stored password. The password is write-only.
   */
  saveFrigate: (body: {
    base_url: string;
    username?: string;
    password?: string;
    clear_credentials?: boolean;
    rtsp_username?: string;
    rtsp_password?: string;
  }) =>
    request<{ ok: boolean; error?: string; connection?: FrigateStatus }>('POST', '/api/frigate/config', body),
  forgetFrigate: () => request<{ ok: boolean }>('DELETE', '/api/frigate/config'),

  /** Overseerr (#111). The API key goes in and never comes back out. */
  getOverseerr: () => request<OverseerrStatus>('GET', '/api/media/config'),
  saveOverseerr: (body: { base_url: string; api_key?: string }) =>
    request<{ ok: boolean; error?: string; version?: string; connection: OverseerrStatus }>(
      'POST', '/api/media/config', body,
    ),
  forgetOverseerr: () => request<{ ok: boolean }>('DELETE', '/api/media/config'),
  // Immich, for the picture library (backend pictures/immich.py).
  getImmich: () => request<KeyedConnectionStatus>('GET', '/api/pictures/immich'),
  saveImmich: (body: { base_url: string; api_key?: string }) =>
    request<{ ok: boolean; error?: string; albums?: number; connection: KeyedConnectionStatus }>('POST', '/api/pictures/immich', body),
  forgetImmich: () => request<{ ok: boolean }>('DELETE', '/api/pictures/immich'),
  // Synology Photos (backend pictures/synology.py): saving signs in and counts the albums.
  getSynology: () => request<SynologyStatus>('GET', '/api/pictures/synology'),
  saveSynology: (body: { base_url: string; account: string; password?: string }) =>
    request<{ ok: boolean; error?: string; albums?: number; connection: SynologyStatus }>('POST', '/api/pictures/synology', body),
  forgetSynology: () => request<{ ok: boolean }>('DELETE', '/api/pictures/synology'),
  synologyAlbums: () => request<{ albums: SynologyAlbum[]; error: string }>('GET', '/api/pictures/synology/albums'),

  /**
   * Mealie (recipes). Token in and never back out, same as every other
   * connection. There is no separate test route: the save reports what is
   * stored, and `mealieStatus` is the reachability probe used as the evidence
   * that it works — the same "prove it, don't just say saved" pattern as Frigate.
   */
  /** Tunarr (#310): live TV channels. No sign-in: saving asks Tunarr for its version, and saves only then. */
  getTunarr: () => request<TunarrStatus>('GET', '/api/tunarr/config'),
  saveTunarr: (body: { base_url: string }) => request<TunarrStatus & { channels: number }>('PUT', '/api/tunarr/config', body),
  forgetTunarr: () => request<TunarrStatus>('DELETE', '/api/tunarr/config'),
  tunarrOptions: (body: { convert_sound?: boolean }) => request<TunarrStatus>('PUT', '/api/tunarr/options', body),
  /** Jellyfin and Emby (#354): saving asks the server for its name and the user, and saves only then. The key is never returned. */
  getMediaServers: () => request<{ servers: MediaServerStatus[] }>('GET', '/api/media-servers'),
  saveMediaServer: (kind: MediaServerKind, body: { base_url: string; api_key?: string; user: string }) =>
    request<{ servers: MediaServerStatus[]; connected: MediaServerStatus }>('PUT', `/api/media-servers/${kind}`, body),
  forgetMediaServer: (kind: MediaServerKind) => request<{ servers: MediaServerStatus[] }>('DELETE', `/api/media-servers/${kind}`),
  refreshMediaServer: (kind: MediaServerKind) =>
    request<{ servers: MediaServerStatus[]; ok: boolean }>('POST', `/api/media-servers/${kind}/refresh`),
  /** The house guide (Homedocs): saving reads what the link shares, and saves only when it shares pages. */
  getHouseGuide: () => request<HouseGuideStatus>('GET', '/api/house-guide/config'),
  saveHouseGuide: (body: { link: string }) => request<HouseGuideStatus & { pages: number }>('PUT', '/api/house-guide/config', body),
  forgetHouseGuide: () => request<HouseGuideStatus>('DELETE', '/api/house-guide/config'),
  houseGuideOptions: (body: { guests?: boolean; kids?: boolean }) => request<HouseGuideStatus>('PUT', '/api/house-guide/options', body),
  /** HDHomeRun (#314): antenna channels. No sign-in: saving asks the tuner for its discover.json, and saves only then. */
  getHdhomerun: () => request<HdhrStatus>('GET', '/api/hdhomerun/config'),
  saveHdhomerun: (body: { base_url: string }) => request<HdhrStatus>('PUT', '/api/hdhomerun/config', body),
  forgetHdhomerun: () => request<HdhrStatus>('DELETE', '/api/hdhomerun/config'),
  findHdhomerun: () => request<{ tuners: HdhrFound[] }>('POST', '/api/hdhomerun/find'),
  testHdhomerun: () => request<HdhrTest>('POST', '/api/hdhomerun/test'),
  hdhomerunOptions: (body: { guide?: boolean; networks?: Record<string, string> }) => request<HdhrStatus>('PUT', '/api/hdhomerun/options', body),
  getMealie: () => request<MealieStatus>('GET', '/api/mealie/config'),
  saveMealie: (body: { base_url: string; token?: string }) =>
    request<MealieStatus>('PUT', '/api/mealie/config', body),
  mealieStatus: () => request<{ available: boolean; version: string }>('GET', '/api/mealie/status'),
  /** Where the meal plan's "Add to shopping list" goes: HA's to-do list or Mealie's own. */
  getMealSettings: () => request<MealSettings>('GET', '/api/mealie/meal-settings'),
  saveMealSettings: (body: MealSettings) => request<MealSettings>('PUT', '/api/mealie/meal-settings', body),
  /** Meals to groceries: the house's staples, aisle order, and aisle headings per list. */
  getGroceries: () => request<GrocerySettings>('GET', '/api/groceries/settings'),
  saveGroceries: (body: { staples?: string[]; aisle_order?: string[]; grouping?: Record<string, GroupingMode> }) =>
    request<GrocerySettings>('PUT', '/api/groceries/settings', body),
  /** What is still to buy on a shopping list, by aisle, to share as text (`list`: another list than the meals' own). */
  shareGroceries: (list = '') =>
    request<GroceryShare>('GET', `/api/groceries/share${list ? `?list=${encodeURIComponent(list)}` : ''}`),
  /** What is already on a shopping list, put in the order it is shopped (#136). */
  sortGroceries: (list = '') =>
    request<GrocerySort>('POST', '/api/groceries/sort', { list }),
  mealieShoppingLists: () =>
    request<{ lists: Array<{ id: string; name: string }> }>('GET', '/api/mealie/shopping-lists'),

  /**
   * Music Assistant. The PUT verifies by actually connecting and
   * authenticating rather than pinging the host — `music.json` is written
   * `verified:false` until a real socket proves the token — so the save *is*
   * the test: a failure comes back as the stored config plus `error`/`code`.
   */
  getMusic: () => request<MusicStatus>('GET', '/api/music/config'),
  saveMusic: (body: { base_url: string; token?: string }) =>
    request<MusicStatus & { error?: string; code?: string }>('PUT', '/api/music/config', body),
  musicStatus: () => request<{ available: boolean; server: string }>('GET', '/api/music/status'),
  /** Clears the stored server and closes the socket; answers with the (now empty) public config. */
  forgetMusic: () => request<MusicStatus>('DELETE', '/api/music/config'),

  /**
   * Watch targets (the media center's per-room power → app → play chains).
   * Read-only here so they are discoverable in the admin; a target is authored
   * against real entity ids through the API (POST /api/media/watch/targets).
   */
  getWatchTargets: () => request<{ targets: WatchTarget[] }>('GET', '/api/media/watch/targets'),

  /**
   * Anonymous viewer access (#75). Read for `local_network_configured`: the
   * home/away presence conditions only mean anything when a trusted LAN CIDR
   * is set on the server, so the rule editor grays them out otherwise.
   */
  getAccess: () => request<AccessConfig>('GET', '/api/access'),
  /**
   * What an unauthenticated phone on the trusted LAN is served. `null` turns
   * guest access off — anonymous requests are refused, as they always were.
   * The server refuses a board that has never been published (#75).
   */
  saveAccess: (body: { guest_dashboard_id: string | null }) =>
    request<AccessConfig>('PUT', '/api/access', body),
};

export const frigateApi = {
  // --- frigate ----------------------------------------------------------
  listCameras: () =>
    request<{ configured: boolean; cameras: FrigateCamera[] }>('GET', '/api/frigate/cameras'),
  /** Home Assistant's own cameras (a house without Frigate): never an error, no Home Assistant is none. */
  listHaCameras: () =>
    request<{ cameras: { entity_id: string; name: string; stream: boolean }[]; error?: string }>('GET', '/api/ha-camera/cameras'),
  saveCameraNames: (names: Record<string, string>) =>
    request<{ names: Record<string, string> }>('PUT', '/api/frigate/camera-names', { names }),
};

/** A list's aisle headings: once it has had a meal's ingredients, always, or never. */
export type GroupingMode = 'auto' | 'on' | 'off';

/** GET /api/groceries/settings */
export interface GrocerySettings {
  aisles: string[];
  staples: string[];
  aisle_order: string[];
  lists: Record<string, { grouping: GroupingMode; fed: boolean }>;
}

/** GET /api/groceries/share — the list as it is shopped: what is left, under its aisles in the house's order. */
export interface GroceryShare {
  target: 'home_assistant' | 'mealie';
  lists: Array<{ id: string; name: string }>;
  list: string;
  name: string;
  count: number;
  /** `label`: one of the house's own Mealie labels, a heading of its own. */
  groups: Array<{ aisle: string; label?: string; items: string[] }>;
}

/** POST /api/groceries/sort — how many items moved, of how many on the list. */
export interface GrocerySort {
  target: 'home_assistant' | 'mealie';
  list: string;
  name: string;
  count: number;
  moved: number;
}

/** GET /api/mealie/meal-settings — `entity` empty: the screen's board's list, else todo.shopping_list. */
export interface MealSettings {
  target: 'home_assistant' | 'mealie';
  entity: string;
  list_id: string;
  /** Cook mode: a recipe's ticked steps untouched this many hours start again at step 1. */
  cook_stale_hours?: number;
}

/** GET /api/hdhomerun/config: the tuner, its channels to pick from, and each broadcast network's channel. */
export interface HdhrStatus {
  configured: boolean;
  base_url: string;
  model: string;
  name: string;
  firmware: string;
  tuner_count: number;
  guide: boolean;
  networks: Record<string, string>;
  channels: { number: string; name: string }[];
  /** `number` "" = not on the antenna; `from_guide` = the guide's pick; `picked` = the admin's own. */
  network_channels: { network: string; number: string; from_guide: boolean; picked: boolean }[];
  error: string;
  guide_error: string;
}

/** POST /api/hdhomerun/find: a tuner found and checked, to pick. */
export interface HdhrFound {
  base_url: string;
  name: string;
  model: string;
  tuner_count: number;
}

/** POST /api/hdhomerun/test. */
export type HdhrTest =
  | { ok: false; error: string }
  | { ok: true; model: string; tuner_count: number; free_tuners: number; channels: number; drm_skipped: number; guide: 'ok' | 'off' | 'failed'; guide_error?: string };

export type MediaServerKind = 'jellyfin' | 'emby';

/** GET /api/media-servers: one server's connection (never its key). */
export interface MediaServerStatus {
  kind: MediaServerKind;
  name: string;
  configured: boolean;
  base_url: string;
  has_key: boolean;
  /** Whose rows: empty for the server's first administrator. */
  user: string;
  /** What the server said it is when it was saved. */
  server: { name?: string; version?: string; id?: string };
  /** When its rows were last read (epoch seconds), and why the last read failed. */
  read_at: number | null;
  error: string;
  /** How many titles each row has now. */
  rows: Record<string, number>;
}

/** GET /api/tunarr/config: the address Homeframe and the TVs reach Tunarr at, and the version it said. */
export interface TunarrStatus {
  configured: boolean;
  base_url: string;
  version: string;
  /** The TVs play the channels through Homeframe, sound made AC-3 so every TV plays it (on unless turned off). */
  convert_sound?: boolean;
  /** This server has ffmpeg, so it can convert. */
  sound_available?: boolean;
}

/** GET /api/house-guide/config: where the guide is read from. The link itself is never sent back. */
export interface HouseGuideStatus {
  configured: boolean;
  base_url: string;
  /** A Guest TV may show the guide (off unless turned on, and off again for a different link). */
  guests: boolean;
  /** The same for a Kid TV. */
  kids: boolean;
}

/** GET /api/mealie/config — the token is never in this shape, only `has_token`. */
export interface MealieStatus {
  configured: boolean;
  base_url: string;
  has_token: boolean;
}

/** GET /api/music/config — `verified` is whether a real socket ever authenticated. */
export interface MusicStatus {
  configured: boolean;
  base_url: string;
  verified: boolean;
  has_token: boolean;
}

/** One media-center watch target — all plain entity ids and names, no secrets. */
export interface WatchTarget {
  name: string;
  power_remote: string;
  power_activity: string;
  app_remote: string;
  app_activity: string;
  plex_entity: string;
  wait_seconds: number;
  movie_library: string;
  show_library: string;
  /** A TV running the Homeframe app, listed with no target written for it. */
  auto?: boolean;
  tv_id?: string;
}

/** GET /api/access — the anonymous-viewer record plus the one derived signal. */
export interface AccessConfig {
  guest_dashboard_id: string | null;
  /** Whether HOMEFRAME_TRUSTED_LOCAL_CIDRS is set, so home/away can classify at all. */
  local_network_configured: boolean;
  schema_version?: number;
  /** Locks, the alarm, garage doors, gates and doors on the guest board (#331). */
  guarded?: { id: string; name: string }[];
  /** Whether the visitors' profile lets them unlock or open those. */
  guarded_open?: boolean;
  visitors_profile?: string;
}

export interface DiscoveredHa {
  name: string;
  host: string | null;
  port: number | null;
  addresses: string[];
  base_url: string | null;
  version: string | null;
}

export interface HaConnection {
  configured: boolean;
  base_url: string | null;
  token_set: boolean;
  verified: boolean;
  /**
   * How it is connected: `addon` is the Supervisor's own connection when
   * Homeframe runs as a Home Assistant add-on — nothing to type, replace or
   * forget; `token` is an address and token somebody saved.
   */
  /** addon: the Supervisor's connection; oauth: signed in with Home Assistant; token: a pasted long-lived token. */
  via?: 'addon' | 'oauth' | 'token' | null;
}

/** A machine API token as the admin sees it: never the token itself. */
export interface ApiToken {
  id: string;
  name: string;
  scope: string;
  created_at: string;
  created_by: string | null;
  last_used_at: string | null;
}

export interface MqttStatus {
  configured: boolean;
  connected: boolean;
  connection: {
    host: string;
    port: number;
    username: string | null;
    prefix?: string;
    tls?: boolean;
  } | null;
}

export interface FrigateStatus {
  configured: boolean;
  base_url: string | null;
  credentials_set: boolean;
  verified: boolean;
  /** Whether go2rtc's RTSP login is stored; its password never comes back. */
  rtsp_auth?: boolean;
  rtsp_username?: string | null;
}

export interface OverseerrStatus {
  configured: boolean;
  base_url: string;
  has_api_key: boolean;
  verified: boolean;
}

/** A service reached by an address and an API key; the key is never sent back. */
/** GET /api/pictures/synology: the password is never in this shape, only `has_password`. */
export interface SynologyStatus {
  configured: boolean;
  base_url: string;
  account: string;
  verified: boolean;
  has_password: boolean;
}

/** One Synology Photos album, to make a Homeframe album of. */
export interface SynologyAlbum {
  id: string;
  name: string;
  count: number;
}

export interface KeyedConnectionStatus {
  configured: boolean;
  base_url: string;
  verified: boolean;
  has_api_key: boolean;
}

/** What `POST /api/setup/ha/test` answers. `reason` names the kind of failure. */
export interface HaTestResult {
  ok: boolean;
  ha_version?: string;
  error?: string;
  reason?: 'invalid_url' | 'not_ha' | 'unreachable' | 'timeout' | 'ssl' | 'auth' | 'unknown';
  areas?: number;
  people?: number;
}

export interface HaStatus {
  configured: boolean;
  connected: boolean;
  state: string;
  ha_version: string | null;
  registry_synced: boolean;
  entity_count: number;
}

/** The house's optional scripts for what Homeframe otherwise does itself (or not at all). */
export interface HaHooks {
  /** hook -> `script.<name>`; a hook not listed is not set. */
  scripts: Record<string, string>;
  revision: number;
  /** Every hook: what it is for, and the script name it replaced. */
  hooks: { id: string; label: string; was: string }[];
}
