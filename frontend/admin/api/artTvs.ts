/** Admin API: photos on Samsung Frame TVs in Art Mode (backend api/art_tvs.py, #398). */

import type { PhotoRules } from './frames';
import { request } from './http';

export interface ArtTvSettings {
  name: string;
  on: boolean;
  /** Hours a picture stays; 24 is one a day. */
  every: 3 | 6 | 12 | 24;
  /** The same photos as this room's. */
  room_id: string | null;
  albums: string[];
  leave_out: string[];
  rules: PhotoRules;
  trust_standby: boolean;
}

export interface ArtTv extends ArtTvSettings {
  id: string;
  host: string;
  model: string;
  year: number;
  paired: boolean;
  /** A model that says "standby" both in Art Mode and when it is off. */
  standby_in_art: boolean;
  status: {
    outcome: string;
    stopped: string;
    /** Seconds since 1970. */
    changed_at: number | null;
    checked_at: number | null;
    /** How many of Homeframe's pictures are on the TV. */
    pictures: number;
  };
}

export interface ArtTvs {
  feature_on: boolean;
  tvs: ArtTv[];
  /** Rooms with photos of their own. */
  rooms: { id: string; name: string }[];
}

const at = (id: string) => `/api/art-tvs/${encodeURIComponent(id)}`;

export const artTvsApi = {
  list: () => request<ArtTvs>('GET', '/api/art-tvs'),
  /** Waits while somebody presses Allow on the TV. */
  add: (host: string) => request<ArtTvs>('POST', '/api/art-tvs', { host }),
  save: (id: string, body: ArtTvSettings) => request<ArtTvs>('PUT', at(id), body),
  pair: (id: string) => request<ArtTvs>('POST', `${at(id)}/pair`),
  change: (id: string) => request<ArtTvs & { outcome: string }>('POST', `${at(id)}/change`),
  /** `left`: how many of Homeframe's pictures could not be taken off. */
  remove: (id: string) => request<ArtTvs & { left: number }>('DELETE', at(id)),
};
