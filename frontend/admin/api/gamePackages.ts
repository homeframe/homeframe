/**
 * Admin API: games other people wrote (#355, backend api/game_packages.py,
 * docs/GAME-PACKAGES.md). One arrives as a file the admin chose; the server
 * checks it, says what it is, and keeps exactly the file the admin looked at.
 */

import { request, requestBytes } from './http';
import { withBase } from '../lib/base';
import { getLocale } from '../../src/core/i18n.js';
import type { RevokeReason } from './customTiles';

export interface GamePackage {
  id: string;
  name: string;
  version: string;
  description: string;
  author: string;
  license: string;
  min_players: number;
  max_players: number;
  /** The languages its own words are in; none said: nobody knows. */
  languages?: string[];
  /** What its author says is new in this version. */
  changes?: string;
  translations?: Record<string, { name?: string; description?: string; changes?: string }>;
  /** The content hash: the same file always has the same one. */
  hash: string;
  bytes: number;
  /** Why a screen last stopped it (the listing only). */
  problem?: { reason: 'load' | 'unresponsive' | 'flood' | 'protocol' | 'navigation'; at: string } | null;
  /** From the gallery, with the maintainers' signature on exactly this version (the listing only). */
  reviewed?: boolean;
  /** Why the community gallery withdrew it; it can't be played any more. */
  revoked?: RevokeReason | null;
}

export interface InspectedGame {
  game: GamePackage;
  installed: boolean;
  /** The version this one would take the place of. */
  replaces: GamePackage | null;
  /** The gallery withdrew exactly this one: it can't be added. */
  revoked?: RevokeReason | null;
  /** From the gallery: whose it is, and that its signature verified. */
  gallery?: { id: string; title: string; author: string; license: string; preview: string; preview_alt: string; reviewed: true };
}

/** The game in the admin's language, where its author gave the words. */
export function localizeGame(game: GamePackage, tag: string = getLocale()): GamePackage {
  const all = game.translations ?? {};
  const words = all[tag] ?? all[tag.split('-')[0] ?? tag];
  return words ? { ...game, name: words.name || game.name, description: words.description || game.description, changes: words.changes || game.changes } : game;
}

/** What was looked at, the game and the one whose place it takes both in the admin's language. */
export const localizeFound = (out: InspectedGame): InspectedGame => ({
  ...out, game: localizeGame(out.game), replaces: out.replaces ? localizeGame(out.replaces) : out.replaces,
});

const BASE = '/api/games/packages';

export const gamePackagesApi = {
  list: () => request<{ enabled: boolean; games: GamePackage[] }>('GET', BASE)
    .then((out) => ({ ...out, games: out.games.map((game) => localizeGame(game)) })),
  /** What a file is; adds nothing. */
  inspect: (file: Blob) => requestBytes<InspectedGame>(`${BASE}/inspect`, file)
    .then(localizeFound),
  /** Add the file, if it is still the one with this fingerprint. */
  install: (file: Blob, hash: string) =>
    requestBytes<{ game: GamePackage; new: boolean }>(`${BASE}?hash=${encodeURIComponent(hash)}`, file)
      .then((out) => localizeGame(out.game)),
  remove: (id: string) => request<{ ok: boolean }>('DELETE', `${BASE}/${encodeURIComponent(id)}`),
  exportUrl: (id: string) => withBase(`${BASE}/export/${encodeURIComponent(id)}`),
};
