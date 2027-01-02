/**
 * Games people made (#355, docs/GAME-PACKAGES.md), inside Household → Chores
 * beside Games: adding a game from a file, and taking it away; the community
 * gallery's reviewed games are a press away (Design → Gallery, which alone
 * asks the gallery anything). Adding is two steps: the file is read and what
 * it is gets shown (GameReview), with its fingerprint, before anything is
 * kept. Each game says which it is: "Reviewed" only while the maintainers'
 * signature on exactly that version verifies, "From a file", or "Withdrawn"
 * (the gallery took it down: nobody can play it). Shown only where the house
 * turned it on.
 */

import { useCallback, useEffect, useState } from 'react';

import { gamePackagesApi, type GamePackage, type InspectedGame } from '../../api/gamePackages';
import { useAction } from '../action';
import { featureById, useFeatures } from '../features/useFeatures';
import { Section } from '../Shell';
import { Button, Chip, FileButton, Note, Status } from '../ui/ad';
import { confirmDialog } from '../ui/confirm';
import { isolate } from '../../../src/core/format.js';
import { t } from '../../../src/core/i18n.js';
import { GameReview } from './GameReview';
import { about, withdrawnWhy } from './gameWords';

export const PACKAGES_FEATURE = 'game_packages';
const QUIET = 'm-0 max-w-[65ch] text-sm text-ink-2';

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

  const games = listing?.games;
  return (
    <Section id="chores-game-packages" title={t('admin.gamePackages.title')} hint={t('admin.gamePackages.hint')}>
      {listing && !listing.enabled ? <Note>{t('admin.gamePackages.needsGames')}</Note> : null}
      <div className="flex flex-wrap items-center gap-sm">
        <a className="hda-btn" href="#/design/gallery/only/game">{t('admin.gamePackages.browse')}</a>
        <FileButton accept=".hfgame,.zip,application/zip" label={t('admin.gamePackages.add.label')} onFile={inspect}>
          {t('admin.gamePackages.add')}
        </FileButton>
      </div>
      {error ? <Status status={{ tone: 'error', message: error }} /> : null}
      <Status status={action.status} />

      {review ? (
        <GameReview found={review.found} busy={action.busy} onInstall={install} onCancel={() => setReview(null)} />
      ) : null}

      {games?.length === 0 ? <Note>{t('admin.gamePackages.empty')}</Note> : null}
      {games && games.length > 0 && (
        <ul className="hda-list m-0 list-none p-0">
          {games.map((game) => (
            <li key={game.id} className="hda-rowitem grid-cols-[minmax(0,1fr)_auto] items-start gap-lg py-md max-[720px]:grid-cols-1">
              <div className="grid min-w-0 gap-xs">
                <div className="flex min-w-0 flex-wrap items-center gap-x-sm gap-y-xs">
                  <span className="hda-table__name" dir="auto">{game.name}</span>
                  {game.revoked
                    ? <Chip tone="alert">{t('admin.gamePackages.revoked')}</Chip>
                    : <Chip tone={game.reviewed ? 'ok' : 'idle'}>{t(game.reviewed ? 'admin.gamePackages.reviewed' : 'admin.gamePackages.fromFile')}</Chip>}
                </div>
                <p className={QUIET}>{about(game)}</p>
                {game.description ? <p className={QUIET} dir="auto">{game.description}</p> : null}
                {game.revoked ? <Note tone="alert">{t('admin.gamePackages.revoked.note', { reason: withdrawnWhy(game.revoked) })}</Note> : null}
                {game.problem ? (
                  <span><Chip tone="warn">{t(`admin.gamePackages.problem.${game.problem.reason}`)}</Chip></span>
                ) : null}
              </div>
              <div className="hda-rowitem__actions self-start pt-px max-[720px]:justify-start">
                {game.revoked ? null : (
                  <a className="hda-btn hda-btn--sm hda-btn--quiet" href={gamePackagesApi.exportUrl(game.id)} download>{t('admin.gamePackages.export')}</a>
                )}
                <Button size="sm" variant="danger" disabled={action.busy} onClick={() => void remove(game)}>{t('admin.gamePackages.remove')}</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
