/**
 * What a game somebody wrote is, before anything is kept (docs/GAME-PACKAGES.md):
 * one review for both ways a game arrives, a file the admin chose and a game
 * from the community gallery. Nothing is added until the button under it.
 *
 * Where it came from is said plainly: a gallery game shows "Reviewed and
 * signed" (the server verified the maintainers' signature on exactly this
 * fingerprint before answering, backend api/gallery.py), a file says nobody
 * reviewed it. What any game can and can't do is the same either way, and said
 * as two lists. An update says what it changes; one the gallery withdrew can't
 * be added.
 */

import { useId } from 'react';

import type { GamePackage, InspectedGame } from '../../api/gamePackages';
import { fromGallery } from '../gallery/words';
import { Button, Chip, Id, Note } from '../ui/ad';
import { isolate } from '../../../src/core/format.js';
import { sentence } from '../../lib/sentence';
import { t } from '../../../src/core/i18n.js';
import { about, languageFit, languagesList, newer, playersWords, withdrawnWhy } from './gameWords';

const QUIET = 'm-0 max-w-[65ch] text-sm text-ink-2';
const LIST = 'm-0 grid max-w-[65ch] gap-px ps-lg text-sm text-ink-2';
const CAN = ['show', 'press', 'score'] as const;
const CANT = ['network', 'names', 'type', 'pay', 'games'] as const;

const kb = (game: GamePackage) => Math.max(1, Math.round(game.bytes / 1024));

/** What taking `from`'s place with `to` changes, a line each. */
export function changesOf(from: GamePackage, to: GamePackage): string[] {
  const row = (key: string, before: string, now: string) =>
    (before === now ? null : t(`admin.gamePackages.changed.${key}`, { before, now }));
  return [
    row('players', playersWords(from), playersWords(to)),
    row('languages', languagesList(from.languages), languagesList(to.languages)),
    kb(from) === kb(to) ? null : t('admin.gamePackages.changed.size', { before: kb(from), now: kb(to) }),
  ].filter((line): line is string => line !== null);
}

export function GameReview({ found, busy, house, onInstall, onCancel }: {
  found: InspectedGame;
  busy: boolean;
  /** The language the house's screens speak, where the caller knows it. */
  house?: string;
  onInstall: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const { game, gallery, replaces } = found;
  const revoked = found.revoked ?? null;
  const update = Boolean(replaces && newer(game.version, replaces.version));
  return (
    <section className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-sm" aria-labelledby={id} data-game-review={gallery ? 'gallery' : 'file'}>
      <div className="flex min-w-0 flex-wrap items-center gap-x-sm gap-y-xs">
        <h3 id={id} className="m-0 text-md font-[650]">
          {t(update ? 'admin.gamePackages.review.updateTitle' : 'admin.gamePackages.review.title', { name: isolate(game.name) })}
        </h3>
        <Chip tone={gallery ? 'ok' : 'idle'}>{t(gallery ? 'admin.gamePackages.reviewed' : 'admin.gamePackages.fromFile')}</Chip>
      </div>
      <p className={QUIET}>{about(game)}{gallery ? <><br />{fromGallery(gallery)}</> : null}</p>
      {game.description ? <p className="m-0 max-w-[65ch] text-sm" dir="auto">{game.description}</p> : null}
      <p className={QUIET}>{languageFit(game.languages, house).words}</p>

      {replaces ? (
        <div className="grid gap-xs">
          <p className="m-0 max-w-[65ch] text-sm">{t('admin.gamePackages.review.replaces', { name: isolate(replaces.name), version: replaces.version })}</p>
          <ul className={LIST}>
            <li dir="auto">
              {game.changes ? t('admin.gamePackages.changed.said', { text: isolate(game.changes) }) : t('admin.gamePackages.changed.unsaid')}
            </li>
            {changesOf(replaces, game).map((line) => <li key={line}>{line}</li>)}
          </ul>
          {!update ? <Note>{t('admin.gamePackages.review.older', { version: replaces.version })}</Note> : null}
          {replaces.reviewed && !gallery ? <Note tone="alert">{t('admin.gamePackages.review.wasReviewed')}</Note> : null}
        </div>
      ) : null}

      <div className="grid gap-sm">
        <div className="grid gap-xs">
          <h4 className="m-0 text-sm font-[650]">{t('admin.gamePackages.cant')}</h4>
          <ul className={LIST}>{CANT.map((what) => <li key={what}>{t(`admin.gamePackages.cant.${what}`)}</li>)}</ul>
        </div>
        <div className="grid gap-xs">
          <h4 className="m-0 text-sm font-[650]">{t('admin.gamePackages.can')}</h4>
          <ul className={LIST}>{CAN.map((what) => <li key={what}>{t(`admin.gamePackages.can.${what}`)}</li>)}</ul>
        </div>
      </div>

      <p className={`${QUIET} [overflow-wrap:anywhere]`}>
        {sentence('admin.gamePackages.review.hash', { hash: <Id>{game.hash}</Id> })}
      </p>
      {gallery ? <p className={QUIET}>{t('admin.customTiles.review.hashGallery')}</p> : null}
      {revoked ? <Note tone="alert">{t('admin.gamePackages.review.revoked', { reason: withdrawnWhy(revoked) })}</Note> : null}
      {!revoked && found.installed ? <Note>{t('admin.gamePackages.review.already')}</Note> : null}
      <Note>{t(gallery ? 'admin.gamePackages.review.reviewedNote' : 'admin.gamePackages.review.fileNote')}</Note>
      <div className="flex flex-wrap gap-sm">
        <Button variant="primary" disabled={found.installed || Boolean(revoked) || busy} onClick={onInstall}>
          {update ? t('admin.gamePackages.review.update', { version: game.version }) : t('admin.gamePackages.review.install')}
        </Button>
        <Button variant="quiet" onClick={onCancel}>{t('admin.gamePackages.review.cancel')}</Button>
      </div>
    </section>
  );
}
