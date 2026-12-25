/**
 * Seasons: the holiday movie row on the TVs' home screen ("For Halloween",
 * "Christmas movies"), a tab beside New in Plex while a season is on and the
 * Plex library has enough titles for it. The rest of the year nothing shows.
 *
 * Four parts: the Plex library the titles come from (read once a day by the
 * server), Overseerr/Seerr for the classics that aren't in Plex (the media
 * center's connection, shown here too), what the row shows on a day, and the
 * seasons themselves — their dates, how titles are found, titles pinned to one
 * or kept out of it, and the classics to suggest for request.
 * The backend is `homeframe/seasons` behind `/api/tv-hub/seasons`.
 */

import { useCallback, useEffect, useState } from 'react';

import { ApiError } from '../api';
import {
  ago, tvHub,
  type PlexTitle, type Season, type SeasonPick, type SeasonPreview, type SeasonsView, type SeasonSuggestion,
  type SeasonWindow, type SuggestionState,
} from '../tvhub';
import { useAction } from './action';
import { confirmDialog } from './ui/confirm';
import { Button, Check, Chip, ChipButton, Empty, Field, Input, Note, RowForm, Select, Status, StatusWord } from './ui/ad';
import { Section } from './Shell';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';

/** Month, weekday and ordinal words, said from the catalog when they are asked for. */
const month = (m: number) => t(`admin.seasons.month.${m}`);
const weekday = (d: number) => t(`admin.seasons.weekday.${d + 1}`);
const nthWord = (n: number) => (n === -1 ? t('admin.seasons.nth.last') : n >= 1 && n <= 5 ? t(`admin.seasons.nth.${n}`) : String(n));
const MONTH_NUMBERS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12];
const WEEKDAY_NUMBERS = [0, 1, 2, 3, 4, 5, 6];

/** "2026-10-01" → "Oct 1" (no time zone: the server's dates are plain days). */
export function shortDay(iso: string): string {
  const [, m, d] = iso.split('-').map(Number);
  return m && d ? `${month(m)} ${d}` : iso;
}

/** How a window reads in a row: "Oct 1 – Oct 31", "Easter −14 / +1 days". */
export function describeWindow(w: SeasonWindow): string {
  if (w.kind === 'fixed') return `${shortDay(`2000-${w.start}`)} – ${shortDay(`2000-${w.end}`)}`;
  const around = t('admin.seasons.window.around', { before: w.before, after: w.after });
  if (w.kind === 'easter') return t('admin.seasons.window.easter', { around });
  return t('admin.seasons.window.nth', { nth: nthWord(w.nth), weekday: weekday(w.weekday), month: month(w.month), around });
}

const words = (list: string[]) => list.join(', ');
const unwords = (text: string) => text.split(',').map((w) => w.trim()).filter(Boolean);
const label = (p: { title: string; year: number | null }) => (p.year ? `${isolate(p.title)} (${p.year})` : isolate(p.title) || t('admin.seasons.untitled'));

/** Where a suggested title stands, as the editor says it. */
export const SUGGESTION_STATE: Record<SuggestionState, string> = {
  in_plex: 'admin.seasons.state.in_plex',
  requestable: 'admin.seasons.state.requestable',
  requested: 'admin.seasons.state.requested',
  coming_soon: 'admin.seasons.state.coming_soon',
  available: 'admin.seasons.state.available',
  not_found: 'admin.seasons.state.not_found',
  not_checked: 'admin.seasons.state.not_checked',
  no_requests: 'admin.seasons.state.no_requests',
};
/** The suggestions that are tiles on the TVs. */
const ON_TV: SuggestionState[] = ['requestable', 'requested', 'coming_soon'];

/** "Hocus Pocus (1993)" or "Hocus Pocus 1993" → a title and its year; a bare title has none. */
export function parseSuggestion(text: string): SeasonSuggestion | null {
  const m = text.trim().match(/^(.*?)[\s,]*\(?((?:18|19|20)\d\d)\)?$/);
  const title = (m && m[1] ? m[1] : text).trim();
  if (!title) return null;
  return { title, year: m && m[1] ? Number(m[2]) : null };
}

function newSeason(taken: string[]): Season {
  let n = 1;
  while (taken.includes(`custom-${n}`)) n += 1;
  return {
    id: `custom-${n}`, name: t('admin.seasons.newSeason'), title: '', enabled: true, builtin: false,
    window: { kind: 'fixed', start: '01-01', end: '01-07' },
    collections: [], labels: [], genres: [], keywords: [], summary_keywords: [], avoid_genres: ['Horror'],
    include: [], exclude: [], min_count: 3, shows: false, suggest: [],
  };
}

// --- where the titles and requests come from ---------------------------------

/** Plex and Overseerr are set up once, in Settings → Connections; Seasons says how they are. */
function Sources({ view }: { view: SeasonsView }) {
  const lib = view.library;
  const requests = view.requests;
  return (
    <Section
      id="seasons-sources"
      title={t('admin.seasons.sources.title')}
      hint={t('admin.seasons.sources.hint')}
    >
      <ul className="m-0 grid list-none gap-xs p-0">
        <li className="flex flex-wrap items-center gap-sm">
          <StatusWord tone={!view.plex.configured ? 'idle' : lib.error ? 'warn' : 'ok'}>
            {t('admin.seasons.plex', { state: !view.plex.configured ? 'off' : lib.error ? 'problem' : 'on' })}
          </StatusWord>
          <span className="text-sm text-ink-2">
            {view.plex.configured
              ? lib.scanned_at ? `${t('admin.seasons.sources.read', { count: lib.items, ago: ago(lib.scanned_at) })}${lib.error ? t('admin.seasons.sources.lastTry', { error: lib.error }) : ''}` : t('admin.seasons.sources.notRead')
              : t('admin.seasons.sources.needsPlex')}
          </span>
          <a className="hda-link inline-flex min-h-11 items-center" href="#/settings">{view.plex.configured ? t('admin.seasons.sources.changeConnections') : t('admin.seasons.sources.setUpPlex')}</a>
        </li>
        <li className="flex flex-wrap items-center gap-sm">
          <StatusWord tone={!requests?.configured ? 'idle' : requests.error ? 'warn' : 'ok'}>
            {t('admin.seasons.overseerr', { state: !requests?.configured ? 'off' : requests.error ? 'problem' : 'on' })}
          </StatusWord>
          <span className="text-sm text-ink-2">
            {requests?.configured && requests.error ? t('admin.seasons.sources.noAnswer', { error: requests.error }) : t('admin.seasons.sources.optional')}
          </span>
          <a className="hda-link inline-flex min-h-11 items-center" href="#/settings">{requests?.configured ? t('admin.seasons.sources.changeConnections') : t('admin.seasons.sources.setUpOverseerr')}</a>
        </li>
      </ul>
    </Section>
  );
}

// --- what the row shows --------------------------------------------------------

function Today({ view, day, onDay }: { view: SeasonsView; day: string; onDay: (d: string) => void }) {
  const shown = view.preview.filter((p) => p.shown);
  return (
    <Section id="seasons-today" title={t('admin.seasons.today.title')}
      hint={t('admin.seasons.today.hint')}>
      <Field label={t('admin.seasons.today.day')}>
        <Input type="date" value={day || view.date} onChange={(event) => onDay(event.target.value)} />
      </Field>
      {shown.length === 0 ? (
        <Empty nothingToDo>{day && day !== view.date ? t('admin.seasons.noRowOn', { day: shortDay(day) }) : t('admin.seasons.noRowToday')}</Empty>
      ) : shown.map((p) => (
        <div key={p.id} aria-label={p.title} role="group">
          <h3 className="hda-h3" dir="auto">{p.title}</h3>
          <div className="hda-chips">
            {p.items.map((item) => (
              <Chip key={item.rating_key} title={item.why} tone={item.watched ? 'idle' : 'plain'}>
                {label(item)}{item.watched ? ` · ${t('admin.seasons.watched')}` : ''}
              </Chip>
            ))}
            {(p.suggested ?? []).filter((s) => ON_TV.includes(s.state)).map((s) => (
              <Chip key={`${s.title}:${s.year}`} tone="idle">
                {label(s)} · {t(SUGGESTION_STATE[s.state])}
              </Chip>
            ))}
          </div>
        </div>
      ))}
    </Section>
  );
}

// --- one season's editor ----------------------------------------------------------

function WindowFields({ value, onChange }: { value: SeasonWindow; onChange: (w: SeasonWindow) => void }) {
  const kind = (k: string) => onChange(
    k === 'easter' ? { kind: 'easter', before: 14, after: 1 }
      : k === 'nth_weekday' ? { kind: 'nth_weekday', month: 11, weekday: 3, nth: 4, before: 7, after: 1 }
        : { kind: 'fixed', start: '10-01', end: '10-31' });
  const num = (text: string) => Math.max(0, Math.min(90, Number(text) || 0));
  return (
    <div className="hda-fields hda-fields--pair">
      <Field label={t('admin.seasons.when')}>
        <Select value={value.kind} onChange={(event) => kind(event.target.value)}>
          <option value="fixed">{t('admin.seasons.when.fixed')}</option>
          <option value="easter">{t('admin.seasons.when.easter')}</option>
          <option value="nth_weekday">{t('admin.seasons.when.nth')}</option>
        </Select>
      </Field>
      {value.kind === 'fixed' ? (
        <>
          <Field label={t('admin.seasons.from')}><Input mono value={value.start} onChange={(e) => onChange({ ...value, start: e.target.value })} /></Field>
          <Field label={t('admin.seasons.to')} hint={t('admin.seasons.toHint')}>
            <Input mono value={value.end} onChange={(e) => onChange({ ...value, end: e.target.value })} />
          </Field>
        </>
      ) : (
        <>
          {value.kind === 'nth_weekday' ? (
            <>
              <Field label={t('admin.seasons.which')}>
                <Select value={value.nth} onChange={(e) => onChange({ ...value, nth: Number(e.target.value) })}>
                  {[1, 2, 3, 4, 5, -1].map((n) => <option key={n} value={n}>{nthWord(n)}</option>)}
                </Select>
              </Field>
              <Field label={t('admin.seasons.weekday')}>
                <Select value={value.weekday} onChange={(e) => onChange({ ...value, weekday: Number(e.target.value) })}>
                  {WEEKDAY_NUMBERS.map((d) => <option key={d} value={d}>{weekday(d)}</option>)}
                </Select>
              </Field>
              <Field label={t('admin.seasons.month')}>
                <Select value={value.month} onChange={(e) => onChange({ ...value, month: Number(e.target.value) })}>
                  {MONTH_NUMBERS.map((m) => <option key={m} value={m}>{month(m)}</option>)}
                </Select>
              </Field>
            </>
          ) : null}
          <Field label={t('admin.seasons.daysBefore')}><Input type="number" min={0} max={90} value={value.before} onChange={(e) => onChange({ ...value, before: num(e.target.value) })} /></Field>
          <Field label={t('admin.seasons.daysAfter')}><Input type="number" min={0} max={90} value={value.after} onChange={(e) => onChange({ ...value, after: num(e.target.value) })} /></Field>
        </>
      )}
    </div>
  );
}

function WordField({ label: name, hint, value, onChange }: { label: string; hint?: string; value: string[]; onChange: (v: string[]) => void }) {
  // Typed as text, kept as a list when it loses focus, so a comma can be typed.
  const [text, setText] = useState(words(value));
  useEffect(() => setText(words(value)), [value]);
  return (
    <Field label={name} hint={hint}>
      <Input value={text} onChange={(e) => setText(e.target.value)} onBlur={() => onChange(unwords(text))} />
    </Field>
  );
}

function Picks({ title, picks, onRemove }: { title: string; picks: SeasonPick[]; onRemove: (key: string) => void }) {
  if (picks.length === 0) return null;
  return (
    <div role="group" aria-label={title}>
      <p className="hda-section__hint">{title}</p>
      <div className="hda-chips">
        {picks.map((p) => (
          <ChipButton key={p.rating_key} aria-label={t('admin.seasons.removeTitle', { title: isolate(p.title) })} onClick={() => onRemove(p.rating_key)}>
            {label(p)} ×
          </ChipButton>
        ))}
      </div>
    </div>
  );
}

function TitleSearch({ onPin, onExclude }: { onPin: (t: PlexTitle) => void; onExclude: (t: PlexTitle) => void }) {
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<PlexTitle[] | null>(null);
  const search = () => { tvHub.searchPlex(q.trim()).then(setHits).catch(() => setHits([])); };
  return (
    <div>
      <div className="hda-row">
        <Field label={t('admin.seasons.find')}>
          <Input value={q} placeholder={t('admin.seasons.findPlaceholder')} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && q.trim()) search(); }} />
        </Field>
        <Button disabled={!q.trim()} onClick={search}>{t('admin.seasons.search')}</Button>
      </div>
      {hits === null ? null : hits.length === 0 ? <Empty nothingToDo>{t('admin.seasons.noHits')}</Empty> : (
        <div className="hda-rows">
          {hits.map((hit) => (
            <div className="hda-rowitem" key={hit.rating_key}>
              <span>{label(hit)}{hit.type === 'show' ? ` · ${t('admin.seasons.tvShow')}` : ''}</span>
              <span className="hda-rowitem__actions">
                <Button size="tiny" onClick={() => onPin(hit)}>{t('admin.seasons.pin')}</Button>
                <Button size="tiny" onClick={() => onExclude(hit)}>{t('admin.seasons.keepOut')}</Button>
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Suggestions({ suggest, states, onChange }: {
  suggest: SeasonSuggestion[];
  states: SeasonPreview['suggested'];
  onChange: (next: SeasonSuggestion[]) => void;
}) {
  const [text, setText] = useState('');
  const same = (a: SeasonSuggestion, b: SeasonSuggestion) => a.title.toLowerCase() === b.title.toLowerCase() && a.year === b.year;
  const add = () => {
    const next = parseSuggestion(text);
    if (!next) return;
    onChange([...suggest.filter((s) => !same(s, next)), next]);
    setText('');
  };
  return (
    <div role="group" aria-label={t('admin.seasons.suggested.group')}>
      <p className="hda-section__hint">
        {t('admin.seasons.suggested.hint')}
      </p>
      {suggest.length > 0 ? (
        <div className="hda-chips">
          {suggest.map((s) => {
            const state = states.find((x) => same(x, s))?.state;
            return (
              <ChipButton key={`${s.title}:${s.year}`} aria-label={t('admin.seasons.removeTitle', { title: isolate(s.title) })}
                onClick={() => onChange(suggest.filter((x) => !same(x, s)))}>
                {label(s)}{state ? ` · ${t(SUGGESTION_STATE[state])}` : ''} ×
              </ChipButton>
            );
          })}
        </div>
      ) : null}
      <div className="hda-row">
        <Field label={t('admin.seasons.suggested.label')} hint={t('admin.seasons.suggested.labelHint')}>
          <Input value={text} placeholder={t('admin.seasons.suggested.placeholder')} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && text.trim()) add(); }} />
        </Field>
        <Button disabled={!text.trim()} onClick={add}>{t('admin.seasons.suggested.add')}</Button>
      </div>
    </div>
  );
}

function SeasonEditor({ season, preview, onChange }: { season: Season; preview?: SeasonPreview; onChange: (s: Season) => void }) {
  const set = <K extends keyof Season>(key: K, value: Season[K]) => onChange({ ...season, [key]: value });
  const pick = (t: { rating_key: string; title: string; year: number | null }): SeasonPick => ({ rating_key: t.rating_key, title: t.title, year: t.year });
  const pin = (t: PlexTitle) => onChange({
    ...season,
    include: [...season.include.filter((p) => p.rating_key !== t.rating_key), pick(t)],
    exclude: season.exclude.filter((p) => p.rating_key !== t.rating_key),
  });
  const exclude = (t: { rating_key: string; title: string; year: number | null }) => onChange({
    ...season,
    exclude: [...season.exclude.filter((p) => p.rating_key !== t.rating_key), pick(t)],
    include: season.include.filter((p) => p.rating_key !== t.rating_key),
  });
  return (
    <RowForm title={`${isolate(season.name)}`} hint={t('admin.seasons.editor.hint')}>
      <div className="hda-fields hda-fields--pair">
        <Field label={t('admin.seasons.editor.name')}><Input value={season.name} onChange={(e) => set('name', e.target.value)} /></Field>
        <Field label={t('admin.seasons.editor.rowTitle')} hint={t('admin.seasons.editor.rowTitleHint')}><Input value={season.title} onChange={(e) => set('title', e.target.value)} /></Field>
      </div>
      <WindowFields value={season.window} onChange={(w) => set('window', w)} />
      <div className="hda-fields hda-fields--pair">
        <WordField label={t('admin.seasons.editor.collections')} hint={t('admin.seasons.editor.collectionsHint')} value={season.collections} onChange={(v) => set('collections', v)} />
        <WordField label={t('admin.seasons.editor.labels')} value={season.labels} onChange={(v) => set('labels', v)} />
        <WordField label={t('admin.seasons.editor.genres')} hint={t('admin.seasons.editor.genresHint')} value={season.genres} onChange={(v) => set('genres', v)} />
        <WordField label={t('admin.seasons.editor.avoid')} hint={t('admin.seasons.editor.avoidHint')} value={season.avoid_genres} onChange={(v) => set('avoid_genres', v)} />
        <WordField label={t('admin.seasons.editor.titleWords')} value={season.keywords} onChange={(v) => set('keywords', v)} />
        <WordField label={t('admin.seasons.editor.summaryWords')} value={season.summary_keywords} onChange={(v) => set('summary_keywords', v)} />
        <Field label={t('admin.seasons.editor.fewest')} hint={t('admin.seasons.editor.fewestHint')}>
          <Input type="number" min={1} max={50} value={season.min_count} onChange={(e) => set('min_count', Math.max(1, Math.min(50, Number(e.target.value) || 1)))} />
        </Field>
        <Field label={t('admin.seasons.editor.shows')}>
          <Check label={t('admin.seasons.editor.includeShows')} checked={season.shows} onChange={(e) => set('shows', e.target.checked)} />
        </Field>
      </div>
      <Picks title={t('admin.seasons.editor.pinned')} picks={season.include} onRemove={(key) => set('include', season.include.filter((p) => p.rating_key !== key))} />
      <Picks title={t('admin.seasons.editor.keptOut')} picks={season.exclude} onRemove={(key) => set('exclude', season.exclude.filter((p) => p.rating_key !== key))} />
      <TitleSearch onPin={pin} onExclude={exclude} />
      <Suggestions suggest={season.suggest ?? []} states={preview?.suggested ?? []} onChange={(v) => set('suggest', v)} />
      {preview ? (
        <div role="group" aria-label={t('admin.seasons.editor.matchesGroup', { name: isolate(season.name) })}>
          <p className="hda-section__hint">
            {t('admin.seasons.editor.matched', { count: preview.matched })}
            {preview.curated_only ? t('admin.seasons.editor.curated') : ''}
            {preview.matched < preview.min_count ? t('admin.seasons.editor.tooFew', { min: preview.min_count }) : ''}.
          </p>
          <div className="hda-rows">
            {preview.items.map((item) => (
              <div className="hda-rowitem" key={item.rating_key}>
                <span>
                  <span>{label(item)}</span>
                  <span className="hda-rowitem__meta">{item.why}{item.watched ? ` · ${t('admin.seasons.watched')}` : ''}</span>
                </span>
                <span className="hda-rowitem__actions">
                  {item.match !== 'pinned' ? <Button size="tiny" onClick={() => exclude(item)}>{t('admin.seasons.keepOut')}</Button> : null}
                </span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </RowForm>
  );
}

// --- the section ----------------------------------------------------------------

export function Seasons() {
  const [view, setView] = useState<SeasonsView | null>(null);
  const [draft, setDraft] = useState<Season[]>([]);
  const [dirty, setDirty] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [day, setDay] = useState('');
  const [loadError, setLoadError] = useState('');
  const { status, run, busy } = useAction();

  const show = useCallback((v: SeasonsView) => {
    setView(v);
    setDraft(v.seasons);
    setDirty(false);
  }, []);
  useEffect(() => {
    tvHub.getSeasons().then(show).catch((cause) => setLoadError(cause instanceof ApiError ? cause.message : String(cause)));
  }, [show]);

  const previewDay = (d: string) => {
    setDay(d);
    tvHub.getSeasons(d || undefined).then((v) => setView((old) => (old ? { ...old, date: v.date, preview: v.preview } : v))).catch(() => undefined);
  };
  const edit = (next: Season) => {
    setDraft((list) => list.map((s) => (s.id === next.id ? next : s)));
    setDirty(true);
  };
  const add = () => {
    const season = newSeason(draft.map((s) => s.id));
    setDraft((list) => [...list, season]);
    setOpen(season.id);
    setDirty(true);
  };
  const remove = async (season: Season) => {
    if (!(await confirmDialog({ title: t('admin.seasons.remove.title', { name: isolate(season.name) }), body: t('admin.seasons.remove.body'), action: t('admin.seasons.remove.action') }))) return;
    setDraft((list) => list.filter((s) => s.id !== season.id));
    setDirty(true);
  };
  const save = () => run(t('admin.seasons.saving'), async () => {
    const out = await tvHub.saveSeasons(draft);
    show(out);
    if (day) previewDay(day);
    return t('admin.seasons.saved');
  });

  if (loadError) return <Section id="seasons" title={t('admin.seasons.title')}><Note tone="alert">{loadError}</Note></Section>;
  if (!view) return <Section id="seasons" title={t('admin.seasons.title')}><Empty nothingToDo>{t('admin.seasons.loading')}</Empty></Section>;
  const previews = new Map(view.preview.map((p) => [p.id, p]));

  return (
    <>
      <Sources view={view} />
      <Today view={view} day={day} onDay={previewDay} />
      <Section
        id="seasons"
        title={t('admin.seasons.title')}
        hint={t('admin.seasons.hint')}
        actions={<Button onClick={add}>{t('admin.seasons.add')}</Button>}
      >
        <div className="hda-rows">
          {draft.map((season) => {
            const p = previews.get(season.id);
            return (
              <div key={season.id}>
                <div className="hda-rowitem" role="group" aria-label={season.name}>
                  <span>
                    <span dir="auto">{season.name}</span>
                    <span className="hda-rowitem__meta">
                      {describeWindow(season.window)}
                      {p ? ` · ${t('admin.seasons.matchedCount', { count: p.matched })}` : ''}
                    </span>
                  </span>
                  <span className="hda-rowitem__actions">
                    {p?.shown ? <Chip tone="live">{t('admin.seasons.onTheTvs')}</Chip>
                      : p?.active ? <Chip tone="warn">{t('admin.seasons.onFew')}</Chip>
                        : p && season.enabled ? <Chip>{t('admin.seasons.next', { day: shortDay(p.starts) })}</Chip> : null}
                    <Check label={t('admin.seasons.on')} checked={season.enabled} onChange={(e) => edit({ ...season, enabled: e.target.checked })} />
                    <Button size="tiny" onClick={() => setOpen(open === season.id ? null : season.id)}>
                      {open === season.id ? t('admin.seasons.close') : t('admin.seasons.edit')}
                    </Button>
                    {!season.builtin ? <Button size="tiny" variant="danger" onClick={() => remove(season)}>{t('admin.seasons.removeButton')}</Button> : null}
                  </span>
                </div>
                {open === season.id ? <SeasonEditor season={season} preview={p} onChange={edit} /> : null}
              </div>
            );
          })}
        </div>
        <div className="hda-row">
          <Button variant="primary" disabled={!dirty || busy} onClick={save}>{t('admin.seasons.save')}</Button>
          {dirty ? <Button disabled={busy} onClick={() => { setDraft(view.seasons); setDirty(false); }}>{t('admin.seasons.discard')}</Button> : null}
          <Status status={status} className="hda-grow" />
        </div>
      </Section>
    </>
  );
}
