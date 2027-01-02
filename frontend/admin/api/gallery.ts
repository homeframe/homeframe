/**
 * Admin API: the community gallery (backend api/gallery.py). The server reads
 * the published list and the pictures, so the browser only ever talks to this
 * Homeframe; installing stages the file for the usual review (api/packages.ts).
 */

import { request } from './http';
import type { Staged } from './packages';
import { localizeGame, type GamePackage, type InspectedGame } from './gamePackages';

export interface GalleryEntry {
  id: string;
  kind: 'board' | 'theme' | 'tile' | 'game';
  title: string;
  /** A GitHub handle. */
  author: string;
  description: string;
  devices: string[];
  requires: { id: string; name: string }[];
  license: string;
  /** This server's re-encoded copy of the picture. */
  preview: string;
  preview_alt: string;
  preview_size: [number, number];
  /** "Try in the demo": the published demo, opened on the closest screen; null when it has none. */
  demo: string | null;
  /** A theme's shipped starting point, which is what the demo shows. */
  based_on: string | null;
  based_on_name: string | null;
  /** The file itself, on the gallery's site. */
  download: string;
  sha256: string;
  installed: boolean;
  /** A custom tile: its signed version and fingerprint, and the newest version installed here. */
  tile: { version: string; fingerprint: string; installed_version: string | null; update: boolean } | null;
  /** A game somebody wrote: its signed version and fingerprint, who can play, the languages its
   *  own words are in, its name and description in others, and the version added here. */
  game?: {
    version: string; fingerprint: string; min_players: number; max_players: number;
    languages: string[]; words: Record<string, { name?: string; description?: string }>;
    installed_version: string | null; update: boolean;
  } | null;
}

export interface GalleryListing {
  /** The host the list came from. */
  source: string;
  /** The gallery's page on the docs site. */
  page: string;
  /** How to share your own (the contributor guide). */
  contribute: string;
  /** Entries the list had that this Homeframe can't read (a newer kind). */
  skipped: number;
  /** Custom tiles in the list without the maintainers' signature: never shown. */
  unsigned: number;
  /** Tiles installed here that the gallery has just withdrawn. */
  withdrawn: number;
  /** Whether Custom tiles are switched on (a tile can't be installed otherwise). */
  tiles_on: boolean;
  /** Whether Games people made are switched on (off: the list leaves games out). */
  games_on?: boolean;
  /** Games in the list without the maintainers' signature: never shown. */
  unsigned_games?: number;
  /** Games added here that the gallery has just withdrawn. */
  games_withdrawn?: number;
  /** The language the house's screens speak ("auto": each device's own). */
  language?: string;
  entries: GalleryEntry[];
}

export const galleryApi = {
  galleryEntries: (fresh = false) =>
    request<GalleryListing>('GET', fresh ? '/api/gallery?fresh=true' : '/api/gallery'),
  /** Downloads the entry's file on the server, checks it against the list, and holds it for review. */
  stageGalleryEntry: (id: string) =>
    request<Staged>('POST', `/api/gallery/${encodeURIComponent(id)}/stage`, {}),
  /** A game, downloaded and checked against the maintainers' signature; adds nothing. */
  reviewGalleryGame: (id: string) =>
    request<InspectedGame>('POST', `/api/gallery/${encodeURIComponent(id)}/game`, {})
      .then((out) => ({ ...out, game: localizeGame(out.game) })),
  /** Add exactly the fingerprint the admin reviewed. */
  installGalleryGame: (id: string, fingerprint: string) =>
    request<{ game: GamePackage; new: boolean }>('POST', `/api/gallery/${encodeURIComponent(id)}/game/install`, { fingerprint })
      .then((out) => localizeGame(out.game)),
};
