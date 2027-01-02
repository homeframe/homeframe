/**
 * Games people made (#355, docs/GAME-PACKAGES.md), inside Household → Chores
 * beside Games: adding a game from a file, and taking it away. Adding is two
 * steps: the file is read and what it is gets shown, with its fingerprint,
 * before anything is kept. There is nothing to approve, because a game can ask
 * for nothing: it says so here. Shown only where the house turned it on.
 */

import { useCallback, useEffect, useState } from 'react';

import { gamePackagesApi, type GamePackage, type InspectedGame } from '../../api/gamePackages';
import { useAction } from '../action';
import { featureById, useFeatures } from '../features/useFeatures';
import { Section } from '../Shell';
import { Button, Chip, FileButton, Id, Note, Status } from '../ui/ad';
import { confirmDialog } from '../ui/confirm';
import { isolate } from '../../../src/core/format.js';
import { sentence } from '../../lib/sentence';
import { t } from '../../../src/core/i18n.js';

export const PACKAGES_FEATURE = 'game_packages';
const QUIET = 'm-0 max-w-[65ch] text-sm text-ink-2';

/** "Version 1.0.0 · by Alex · 2 to 8 players". */
function about(game: GamePackage): string {
  return [
    t('admin.gamePackages.version', { version: game.version }),
    game.author ? t('admin.gamePackages.by', { author: isolate(game.author) }) : null,
    t('admin.gamePackages.players', { min: game.min_players, max: game.max_players }),
  ].filter(Boolean).join(' · ');
}

export function GamePackages() {
  const on = Boolean(featureById(useFeatures(), PACKAGES_FEATURE)?.enabled);
  const [listing, setListing] = useState<{ enabled: boolean; games: GamePackage[] } | null>(null);
  const [review, setReview] = useState<{ file: File; found: InspectedGame } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const action = useAction();

  const load = useCallback(() => gamePackagesApi.list().then(setListing, (cause: Error) => setError(cause.message)), []);
  useEffect(() => { if (on) void load(); }, [on, load]);

  if (!on) return null;

  const inspect = (file: File) => void action.run(t('admin.gamePackages.reading'), async () => {
    setReview(null);
    setReview({ file, found: await gamePackagesApi.inspect(file) });
    return '';
  });
  const install = () => review && void action.run(t('admin.gamePackages.adding'), async () => {
    const game = await gamePackagesApi.install(review.file, review.found.game.hash);
    setReview(null);
    await load();
    return t('admin.gamePackages.added', { name: isolate(game.name) });
  });
  const remove = async (game: GamePackage) => {
    if (!(await confirmDialog({
      title: t('admin.gamePackages.remove.title', { name: isolate(game.name) }),
      body: t('admin.gamePackages.remove.body'),
      action: t('admin.gamePackages.remove'),
    }))) return;
    void action.run(t('admin.gamePackages.removing'), async () => {
      await gamePackagesApi.remove(game.id);
      await load();
      return t('admin.gamePackages.removed', { name: isolate(game.name) });
    });
  };

  const found = review?.found;
  const games = listing?.games;
  return (
    <Section id="chores-game-packages" title={t('admin.gamePackages.title')} hint={t('admin.gamePackages.hint')}>
      {listing && !listing.enabled ? <Note>{t('admin.gamePackages.needsGames')}</Note> : null}
      <div>
        <FileButton accept=".hfgame,.zip,application/zip" label={t('admin.gamePackages.add.label')} onFile={inspect}>
          {t('admin.gamePackages.add')}
        </FileButton>
      </div>
      {error ? <Status status={{ tone: 'error', message: error }} /> : null}
      <Status status={action.status} />

      {found && (
        <section className="grid min-w-0 gap-sm" aria-labelledby="game-review">
          <h3 id="game-review" className="m-0 text-md font-[650]">{t('admin.gamePackages.review.title', { name: isolate(found.game.name) })}</h3>
          <p className={QUIET}>{about(found.game)}</p>
          {found.game.description ? <p className="m-0 max-w-[65ch] text-sm" dir="auto">{found.game.description}</p> : null}
          <p className={QUIET}>{sentence('admin.gamePackages.review.hash', { hash: <Id>{found.game.hash}</Id> })}</p>
          {found.installed ? <Note>{t('admin.gamePackages.review.already')}</Note> : null}
          {found.replaces ? (
            <Note>{t('admin.gamePackages.review.replaces', { name: isolate(found.replaces.name), version: found.replaces.version })}</Note>
          ) : null}
          <Note>{t('admin.gamePackages.review.note')}</Note>
          <div className="flex flex-wrap gap-sm">
            <Button variant="primary" disabled={found.installed || action.busy} onClick={install}>{t('admin.gamePackages.review.install')}</Button>
            <Button variant="quiet" onClick={() => setReview(null)}>{t('admin.gamePackages.review.cancel')}</Button>
          </div>
        </section>
      )}

      {games?.length === 0 ? <Note>{t('admin.gamePackages.empty')}</Note> : null}
      {games && games.length > 0 && (
        <ul className="hda-list m-0 list-none p-0">
          {games.map((game) => (
            <li key={game.id} className="hda-rowitem grid-cols-[minmax(0,1fr)_auto] items-start gap-lg py-md max-[720px]:grid-cols-1">
              <div className="grid min-w-0 gap-xs">
                <span className="hda-table__name" dir="auto">{game.name}</span>
                <p className={QUIET}>{about(game)}</p>
                {game.description ? <p className={QUIET} dir="auto">{game.description}</p> : null}
                {game.problem ? (
                  <span><Chip tone="warn">{t(`admin.gamePackages.problem.${game.problem.reason}`)}</Chip></span>
                ) : null}
              </div>
              <div className="hda-rowitem__actions self-start pt-px max-[720px]:justify-start">
                <a className="hda-btn hda-btn--sm hda-btn--quiet" href={gamePackagesApi.exportUrl(game.id)} download>{t('admin.gamePackages.export')}</a>
                <Button size="sm" variant="danger" disabled={action.busy} onClick={() => void remove(game)}>{t('admin.gamePackages.remove')}</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
