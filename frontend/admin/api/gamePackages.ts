/**
 * Admin API: games other people wrote (#355, backend api/game_packages.py,
 * docs/GAME-PACKAGES.md). One arrives as a file the admin chose; the server
 * checks it, says what it is, and keeps exactly the file the admin looked at.
 */

import { request, requestBytes } from './http';
import { withBase } from '../lib/base';
import { getLocale } from '../../src/core/i18n.js';

export interface GamePackage {
  id: string;
  name: string;
  version: string;
  description: string;
  author: string;
  license: string;
  min_players: number;
  max_players: number;
  translations?: Record<string, { name?: string; description?: string }>;
  /** The content hash: the same file always has the same one. */
  hash: string;
  bytes: number;
  /** Why a screen last stopped it (the listing only). */
  problem?: { reason: 'load' | 'unresponsive' | 'flood' | 'protocol' | 'navigation'; at: string } | null;
}

export interface InspectedGame {
  game: GamePackage;
  installed: boolean;
  /** The version this one would take the place of. */
  replaces: { name: string; version: string } | null;
}

/** The game in the admin's language, where its author gave the words. */
export function localizeGame(game: GamePackage, tag: string = getLocale()): GamePackage {
  const all = game.translations ?? {};
  const words = all[tag] ?? all[tag.split('-')[0] ?? tag];
  return words ? { ...game, name: words.name || game.name, description: words.description || game.description } : game;
}

const BASE = '/api/games/packages';

export const gamePackagesApi = {
  list: () => request<{ enabled: boolean; games: GamePackage[] }>('GET', BASE)
    .then((out) => ({ ...out, games: out.games.map((game) => localizeGame(game)) })),
  /** What a file is; adds nothing. */
  inspect: (file: Blob) => requestBytes<InspectedGame>(`${BASE}/inspect`, file)
    .then((out) => ({ ...out, game: localizeGame(out.game) })),
  /** Add the file, if it is still the one with this fingerprint. */
  install: (file: Blob, hash: string) =>
    requestBytes<{ game: GamePackage; new: boolean }>(`${BASE}?hash=${encodeURIComponent(hash)}`, file)
      .then((out) => localizeGame(out.game)),
  remove: (id: string) => request<{ ok: boolean }>('DELETE', `${BASE}/${encodeURIComponent(id)}`),
  exportUrl: (id: string) => withBase(`${BASE}/export/${encodeURIComponent(id)}`),
};
