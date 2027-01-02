/** Games people made (#355): what one is, in the household's words. */

import { languageWord } from '../languages';
import type { RevokeReason } from '../../api';
import type { GamePackage } from '../../api/gamePackages';
import { isolate } from '../../../src/core/format.js';
import { formatList, getLocale, t } from '../../../src/core/i18n.js';

/** "2 players or more, up to 8". */
export const playersWords = (game: { min_players: number; max_players: number }) =>
  t('admin.gamePackages.players', { min: game.min_players, max: game.max_players });

/** "Version 1.0.0 · by Alex · 2 players or more, up to 8". */
export function about(game: GamePackage): string {
  return [
    t('admin.gamePackages.version', { version: game.version }),
    game.author ? t('admin.gamePackages.by', { author: isolate(game.author) }) : null,
    playersWords(game),
  ].filter(Boolean).join(' · ');
}

/** "English and German", or that the game doesn't say. */
export const languagesList = (tags: string[] | undefined) =>
  (tags?.length ? formatList(tags.map(languageWord)) : t('admin.gamePackages.languages.unsaid'));

/**
 * Whether the game's own words are in the house's language (the one its
 * screens speak; "auto" or unknown: the admin's), said as a sentence.
 */
export function languageFit(tags: string[] | undefined, house?: string): { fits: boolean; words: string } {
  const tag = house && house !== 'auto' ? house : getLocale();
  const base = (value: string) => value.split('-')[0];
  const fits = (tags ?? []).some((one) => base(one) === base(tag));
  const language = languageWord(base(tag) ?? tag);
  if (!tags?.length) return { fits: false, words: t('admin.gamePackages.languages.unknown') };
  return {
    fits,
    words: fits
      ? t('admin.gamePackages.languages.fits', { language })
      : t('admin.gamePackages.languages.other', { language, list: languagesList(tags) }),
  };
}

/** Whether version `a` is newer than `b` ("1.10.0" than "1.9.0"). */
export function newer(a: string, b: string): boolean {
  const [x, y] = [a, b].map((value) => value.split('.').map(Number));
  for (let i = 0; i < 3; i += 1) {
    const diff = (x?.[i] ?? 0) - (y?.[i] ?? 0);
    if (diff) return diff > 0;
  }
  return false;
}

/** Why the community gallery withdrew a game, from its closed list. */
export const withdrawnWhy = (reason: RevokeReason) => t(`admin.gamePackages.revoked.${reason}`);
