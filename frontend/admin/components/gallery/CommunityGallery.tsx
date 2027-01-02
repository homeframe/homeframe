/**
 * Design → Gallery: boards and themes other households shared (docs/SUBMIT-TO-GALLERY.md,
 * backend api/gallery.py). The server reads the published list and pictures,
 * so this page only ever talks to this Homeframe, and nothing about the house
 * leaves it. A feature (`community_gallery`): off, the page says so with the
 * switch, and the server never asks.
 *
 *   #/design/gallery          every entry, with filters
 *   #/design/gallery/only/game   the same, filtered to one kind from the start
 *   #/design/gallery/<id>     install one: the server downloads it, checks it
 *                             against the list and with the importer's reader,
 *                             then the usual review (ImportTemplate for a board,
 *                             ThemeReview for a theme) asks before anything changes
 *
 * A custom tile is code (docs/CUSTOM-TILES.md). The server lists one only when
 * the maintainers' signature on it verifies, and its install page is the same
 * review as a tile from a file (TileReview): everything it asks for, its
 * fingerprint, and "Reviewed and signed"; the server checks the file and the
 * signature again before answering, and installs only the fingerprint the
 * admin saw. A game somebody wrote (docs/GAME-PACKAGES.md) goes the same way,
 * through the review a game from a file gets (GameReview), and is listed only
 * while Games people made is on. A newer version is offered on its card and
 * never added by itself.
 */

import { useCallback, useEffect, useMemo, useState } from 'react';

import { api, ApiError, isStagedTheme, type GalleryEntry, type GalleryListing, type InspectedTile, type InspectedGame, type Staged } from '../../api';
import { withBase } from '../../lib/base';
import { GameReview } from '../chores/GameReview';
import { languageFit, playersWords } from '../chores/gameWords';
import { Button, Chip, EmptyState, Note, Segmented, Select, Status, Skeleton } from '../ui/ad';
import { ImportTemplate } from '../templates/ImportTemplate';
import { ThemeReview } from '../templates/ThemeReview';
import { TileReview } from '../tiles/TileReview';
import { DEVICES, deviceName, licenseName } from './words';
import { isolate } from '../../../src/core/format.js';
import { getLocale, t } from '../../../src/core/i18n.js';

const KINDS = ['all', 'board', 'theme', 'tile', 'game'] as const;
type Kind = (typeof KINDS)[number];
/** "Works with": anything, or only entries that need nothing beyond Homeframe. */
const ANY = '';
const NOTHING = '-';

export function CommunityGallery({ route, go }: { route: string[]; go: (path: string) => void }) {
  const [, id, kind] = route;
  // `only/<kind>`: two parts, so an entry may still be called "only".
  const only = id === 'only' ? KINDS.find((one) => one === kind) : undefined;
  return id && !only ? <InstallEntry key={id} id={id} go={go} /> : <Listing key={only} go={go} only={only} />;
}

function Listing({ go, only = 'all' }: { go: (path: string) => void; only?: Kind }) {
  const [listing, setListing] = useState<GalleryListing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState<Kind>(only);
  const [device, setDevice] = useState('');
  const [needs, setNeeds] = useState(ANY);

  const load = useCallback((fresh = false) => {
    setBusy(true);
    setError(null);
    api.galleryEntries(fresh)
      .then((out) => setListing(out))
      .catch((cause: ApiError) => setError(cause.message))
      .finally(() => setBusy(false));
  }, []);
  useEffect(() => { load(); }, [load]);

  const entries = listing?.entries ?? [];
  const integrations = useMemo(() => {
    const seen = new Map<string, string>();
    for (const entry of entries) for (const need of entry.requires) seen.set(need.id, need.name);
    return [...seen].sort((a, b) => a[1].localeCompare(b[1]));
  }, [entries]);
  const shown = entries.filter((entry) => (kind === 'all' || entry.kind === kind)
    && (!device || entry.devices.includes(device))
    && (needs === ANY || (needs === NOTHING ? entry.requires.length === 0 : entry.requires.some((need) => need.id === needs))));

  return (
    <div className="grid min-w-0 gap-lg">
      <div className="flex flex-wrap items-end justify-between gap-sm">
        <p className="hda-pagehead__hint m-0 max-w-[65ch]">{t('admin.gallery.intro')}</p>
        <Button variant="quiet" size="sm" state={busy ? 'loading' : 'idle'} disabled={busy} onClick={() => load(true)}>
          {t('admin.gallery.refresh')}
        </Button>
      </div>

      {error ? (
        <div className="grid gap-sm">
          <Status status={{ tone: 'error', message: error }} />
          <div><Button onClick={() => load(true)}>{t('admin.gallery.retry')}</Button></div>
        </div>
      ) : null}
      {!listing && !error ? <Skeleton label={t('admin.gallery.loading')} /> : null}

      {listing && (
        <>
          <div className="flex flex-wrap items-end gap-md" role="group" aria-label={t('admin.gallery.filter.label')}>
            <Segmented<Kind>
              label={t('admin.gallery.filter.kind')}
              value={kind}
              onChange={setKind}
              options={[
                { value: 'all', label: t('admin.gallery.filter.all') },
                { value: 'board', label: t('admin.gallery.filter.boards') },
                { value: 'theme', label: t('admin.gallery.filter.themes') },
                ...(entries.some((entry) => entry.kind === 'tile') ? [{ value: 'tile' as const, label: t('admin.gallery.filter.tiles') }] : []),
                ...(only === 'game' || entries.some((entry) => entry.kind === 'game') ? [{ value: 'game' as const, label: t('admin.gallery.filter.games') }] : []),
              ]}
            />
            <Select className="max-w-[14rem]" aria-label={t('admin.gallery.filter.device')} value={device} onChange={(event) => setDevice(event.target.value)}>
              <option value="">{t('admin.gallery.filter.device.any')}</option>
              {DEVICES.map((value) => <option key={value} value={value}>{deviceName(value)}</option>)}
            </Select>
            <Select className="max-w-[16rem]" aria-label={t('admin.gallery.filter.needs')} value={needs} onChange={(event) => setNeeds(event.target.value)}>
              <option value={ANY}>{t('admin.gallery.filter.needs.any')}</option>
              <option value={NOTHING}>{t('admin.gallery.filter.needs.none')}</option>
              {integrations.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </Select>
            <p className="m-0 text-sm text-ink-2" aria-live="polite">{t('admin.gallery.count', { count: shown.length })}</p>
          </div>

          {listing.withdrawn > 0 ? <Note tone="alert">{t('admin.gallery.withdrawn', { count: listing.withdrawn })}</Note> : null}
          {(listing.games_withdrawn ?? 0) > 0 ? <Note tone="alert">{t('admin.gallery.gamesWithdrawn', { count: listing.games_withdrawn })}</Note> : null}
          {kind === 'game' && !entries.some((entry) => entry.kind === 'game') ? (
            <Note>{t(listing.games_on ? 'admin.gallery.games.none' : 'admin.gallery.games.off')}</Note>
          ) : null}
          {entries.length === 0 ? (
            <EmptyState title={t('admin.gallery.empty.title')}>{t('admin.gallery.empty.body')}</EmptyState>
          ) : (
            <ul className="m-0 grid list-none gap-lg p-0 [grid-template-columns:repeat(auto-fill,minmax(min(100%,18rem),1fr))]">
              {shown.map((entry) => <Card key={entry.id} entry={entry} go={go} tilesOn={listing.tiles_on} house={listing.language} />)}
            </ul>
          )}
          {listing.skipped > 0 ? <Note>{t('admin.gallery.skipped', { count: listing.skipped })}</Note> : null}
          {listing.unsigned > 0 ? <Note>{t('admin.gallery.unsigned', { count: listing.unsigned })}</Note> : null}
          {(listing.unsigned_games ?? 0) > 0 ? <Note>{t('admin.gallery.unsignedGames', { count: listing.unsigned_games })}</Note> : null}

          <section className="grid max-w-[65ch] gap-xs border-t border-rule pt-md" aria-labelledby="gallery-share">
            <h2 id="gallery-share" className="m-0 text-md font-[650]">{t('admin.gallery.share.title')}</h2>
            <p className="m-0 text-sm text-ink-2">{t('admin.gallery.share.body')}</p>
            <p className="m-0 text-sm">
              <a className="hda-link" href={listing.contribute} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
                {t('admin.gallery.share.link')}
              </a>
              <span className="hda-dim hda-small"> · {t('admin.gallery.source', { source: listing.source })}</span>
            </p>
          </section>
        </>
      )}
    </div>
  );
}

/** An entry's title and description in the admin's language, where a game's author gave them. */
function wordsOf(entry: GalleryEntry): { title: string; description: string } {
  const all = entry.game?.words ?? {};
  const tag = getLocale();
  const words = all[tag] ?? all[tag.split('-')[0] ?? tag];
  return { title: words?.name || entry.title, description: words?.description || entry.description };
}

function Card({ entry, go, tilesOn, house }: { entry: GalleryEntry; go: (path: string) => void; tilesOn: boolean; house?: string }) {
  const { title, description } = wordsOf(entry);
  const { game } = entry;
  const code = entry.tile ?? game;
  const titleId = `gallery-${entry.id}`;
  const needs = entry.requires.length
    ? t('admin.gallery.needs', { list: entry.requires.map((need) => need.name).join(', ') })
    : t('admin.gallery.needs.nothing');
  return (
    <li className="grid min-w-0 grid-rows-[auto_1fr] overflow-hidden rounded-lg border border-rule bg-paper-2" aria-labelledby={titleId} data-gallery-entry={entry.id}>
      <img
        src={withBase(entry.preview)}
        alt={entry.preview_alt}
        width={entry.preview_size[0]}
        height={entry.preview_size[1]}
        loading="lazy"
        className="block aspect-[16/10] h-auto w-full bg-paper-3 object-contain"
      />
      <div className="grid min-w-0 content-start gap-xs p-md">
        <div className="flex min-w-0 flex-wrap items-center gap-x-sm gap-y-xs">
          <h2 id={titleId} className="m-0 min-w-0 text-md font-[650] [overflow-wrap:anywhere]" dir="auto">{title}</h2>
          <Chip tone="plain">{t(`admin.gallery.kind.${entry.kind}`)}</Chip>
          {code ? <Chip tone="accent">{t('admin.gallery.reviewed')}</Chip> : null}
          {entry.installed ? <Chip tone="ok">{t('admin.gallery.installed')}</Chip> : null}
        </div>
        <p className="m-0 text-sm text-ink-2">
          {t('admin.gallery.by', { author: entry.author })} · {licenseName(entry.license)}
          {code ? ` · ${t('admin.gallery.version', { version: code.version })}` : ''}
        </p>
        <p className="m-0 text-sm [overflow-wrap:anywhere]" dir="auto">{description}</p>
        <p className="m-0 text-sm text-ink-2">
          {game ? playersWords(game) : `${t('admin.gallery.devices', { list: entry.devices.map(deviceName).join(', ') })} · ${needs}`}
        </p>
        {game ? <p className="m-0 text-sm text-ink-2">{languageFit(game.languages, house).words}</p> : null}
        {entry.based_on_name ? (
          <p className="m-0 text-sm text-ink-2">{t('admin.gallery.try.theme', { base: entry.based_on_name })}</p>
        ) : null}
        {code?.update && code.installed_version ? (
          <p className="m-0 text-sm">{t('admin.gallery.update', { installed: code.installed_version })}</p>
        ) : null}
        {entry.kind === 'tile' && !tilesOn ? <p className="m-0 text-sm text-ink-2">{t('admin.gallery.tilesOff')}</p> : null}
        <div className="mt-xs flex flex-wrap items-center gap-sm">
          <Button size="sm" variant="primary" disabled={entry.kind === 'tile' && !tilesOn} onClick={() => go(`gallery/${entry.id}`)}>
            {t(game?.update ? 'admin.gallery.updateButton' : 'admin.gallery.install')}
          </Button>
          {entry.demo ? (
            <a className="hda-btn hda-btn--sm" href={entry.demo} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">
              {t('admin.gallery.try')}<span className="hda-sr-only"> {t('admin.gallery.opensNew')}</span>
            </a>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function InstallEntry({ id, go }: { id: string; go: (path: string) => void }) {
  const [staged, setStaged] = useState<Staged | null>(null);
  const [tile, setTile] = useState<InspectedTile | null>(null);
  const [game, setGame] = useState<{ found: InspectedGame; house?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    // The list says what the entry is (the server holds it for ten minutes):
    // a tile and a game have their own reviews, which install nothing.
    api.galleryEntries()
      .then((listing) => {
        const entry = listing.entries.find((one) => one.id === id);
        if (entry?.kind === 'game') {
          return api.reviewGalleryGame(id).then((found) => live && setGame({ found, house: listing.language }));
        }
        return entry?.kind === 'tile'
          ? api.reviewGalleryTile(id).then((out) => live && setTile(out))
          : api.stageGalleryEntry(id).then((out) => live && setStaged(out));
      })
      .catch((cause: ApiError) => live && setError(refusal(cause)));
    return () => { live = false; };
  }, [id]);

  const back = { label: t('admin.gallery.back'), to: 'gallery' };
  if (game) return <InstallGame id={id} {...game} go={go} />;
  if (tile) return <InstallTile id={id} found={tile} go={go} back={back} />;
  if (staged) {
    return isStagedTheme(staged)
      ? <ThemeReview staged={staged} go={go} back={back} />
      : <ImportTemplate go={go} initial={staged} back={back} />;
  }
  return (
    <div className="grid gap-sm">
      <div><Button variant="quiet" size="sm" onClick={() => go('gallery')}>{back.label}</Button></div>
      <Status status={error ? { tone: 'error', message: error } : { tone: 'busy', message: t('admin.gallery.fetching') }} />
    </div>
  );
}

const REFUSED = ['mismatch', 'too_big', 'withdrawn', 'changed'];

/** Why a game was refused, in the reader's language where the server named the reason (backend api/gallery.py `Refused`). */
function refusal(cause: ApiError): string {
  const code = (cause.detail as { code?: string } | undefined)?.code;
  return code && REFUSED.includes(code) ? t(`admin.gallery.games.refused.${code}`) : cause.message;
}

function InstallTile({ id, found, go, back }: {
  id: string;
  found: InspectedTile;
  go: (path: string) => void;
  back: { label: string; to: string };
}) {
  const [status, setStatus] = useState<{ tone: 'busy' | 'ok' | 'error'; message: string } | null>(null);
  const [done, setDone] = useState(false);

  const install = async () => {
    setStatus({ tone: 'busy', message: t('admin.gallery.fetching') });
    try {
      // The fingerprint the admin just reviewed: the server refuses any other.
      const out = await api.installGalleryTile(id, found.tile.hash);
      setDone(true);
      setStatus({ tone: 'ok', message: t('admin.gallery.tile.added', { name: isolate(out.tile.name) }) });
    } catch (cause) {
      setStatus({ tone: 'error', message: (cause as ApiError).message });
    }
  };

  return (
    <div className="grid min-w-0 gap-md">
      <div><Button variant="quiet" size="sm" onClick={() => go(back.to)}>{back.label}</Button></div>
      {done ? null : (
        <TileReview found={found} busy={status?.tone === 'busy'} onInstall={() => void install()} onCancel={() => go(back.to)} />
      )}
      {status ? <Status status={status} /> : null}
    </div>
  );
}

function InstallGame({ id, found, house, go }: { id: string; found: InspectedGame; house?: string; go: (path: string) => void }) {
  const [status, setStatus] = useState<{ tone: 'busy' | 'ok' | 'error'; message: string } | null>(null);
  const [done, setDone] = useState(false);
  const list = 'gallery/only/game';

  const install = async () => {
    setStatus({ tone: 'busy', message: t('admin.gallery.fetching') });
    try {
      // The fingerprint the admin just reviewed: the server refuses any other.
      const game = await api.installGalleryGame(id, found.game.hash);
      setDone(true);
      setStatus({ tone: 'ok', message: t('admin.gamePackages.added', { name: isolate(game.name) }) });
    } catch (cause) {
      setStatus({ tone: 'error', message: refusal(cause as ApiError) });
    }
  };

  return (
    <div className="grid min-w-0 gap-md">
      <div><Button variant="quiet" size="sm" onClick={() => go(list)}>{t('admin.gallery.back')}</Button></div>
      {done ? null : (
        <GameReview found={found} busy={status?.tone === 'busy'} house={house} onInstall={() => void install()} onCancel={() => go(list)} />
      )}
      {status ? <Status status={status} /> : null}
      {done ? <div><a className="hda-btn hda-btn--sm" href="#/household/chores">{t('admin.gallery.games.yours')}</a></div> : null}
    </div>
  );
}
