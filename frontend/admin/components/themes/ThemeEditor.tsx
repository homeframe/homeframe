/**
 * One theme, up close (ADMIN-UX-PLAN §8.4, §16.4; the approved comp 07b), at
 * #/design/themes/edit/<id>[/compare].
 *
 * A custom theme is edited here with a short form that can only write token
 * values: each stage's colors on OKLCH sliders (never a CSS string), the
 * bundled typefaces, spacing, corners, motion, the five small switches and one
 * choice on each closed axis. The board on the right is the real runtime
 * wearing the unsaved draft (posted to the frame, compiled by the server's
 * `/api/themes/check`), at the device and stage chosen above it.
 *
 * "Can everyone read it?" lists every pair the server measures. Save stays off
 * while any fails; "Fix contrast" asks the server for the smallest lightness
 * moves that pass and shows each before and after before anything changes.
 *
 * A shipped theme opens read-only: its colors, its contrast and Customize.
 */

import { AlertCircle, ArrowLeft, Check as CheckIcon } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';

import {
  api, THEME_STAGES, type ApiError, type CompiledTheme, type ContrastMove, type ContrastPair, type ContrastReport,
  type DashboardSummary, type ThemeDetail, type ThemeFile, type ThemeStage,
} from '../../api';
import { useUnsaved } from '../../hooks/useUnsavedGuard';
import { isWindowBoard } from '../../lib/boards';
import { channelTrack, parseOklch, withChannel } from '../../lib/oklch';
import { RowMenu } from '../RowMenu';
import { Button, Chip, Field, Input, Note, Segmented, Select, Status, Switch } from '../ui/ad';
import { confirmDialog } from '../ui/confirm';
import { DevicePreview, StageStrip, type DeviceKind } from '../ui/DevicePreview';
import { DEVICES, previewBoard } from './ThemeGallery';
import {
  AXES, AXIS_SWITCHES, changeWords, colourWords, DENSITY, FONTS, HUE_WORDS, MAIN_COLOURS, MOTION, pairWords,
  STAGE_WORDS, tokenWords, VALUE_TEXT, valueWords,
} from './words';
import { t } from '../../../src/core/i18n.js';

type Feedback = { tone: 'ok' | 'error' | 'busy'; message: string } | null;
type Fix = { theme: ThemeFile; moves: ContrastMove[]; contrast: ContrastReport };

/** World colors a theme may carry beyond the main nine; shown only when it has them. */
const MORE_COLOURS = ['band', 'band_ink', 'field_1', 'field_2', 'art_1', 'art_2', 'art_3', 'photo_tint', 'on_photo'];

export function ThemeEditor({ id, compare = false, dashboards, go }: {
  id: string;
  compare?: boolean;
  dashboards: DashboardSummary[];
  go: (path: string) => void;
}) {
  const [detail, setDetail] = useState<ThemeDetail | null>(null);
  const [missing, setMissing] = useState<string | null>(null);
  const [draft, setDraft] = useState<ThemeFile | null>(null);
  const [saved, setSaved] = useState('');
  const [check, setCheck] = useState<{ contrast: ContrastReport; compiled: CompiledTheme } | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [stage, setStage] = useState<ThemeStage>('day');
  const [device, setDevice] = useState<DeviceKind>('tablet');
  const [boardId, setBoardId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Feedback>(null);
  const [fix, setFix] = useState<Fix | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    api.getTheme(id).then((loaded) => {
      if (!live) return;
      setDetail(loaded);
      setDraft(loaded.theme);
      setSaved(JSON.stringify(loaded.theme));
      setCheck({ contrast: loaded.contrast, compiled: loaded.compiled });
      setMissing(null);
    }).catch((cause: ApiError) => {
      if (live) setMissing(cause.status === 404 ? t('admin.themes.editor.gone') : cause.message);
    });
    return () => { live = false; };
  }, [id]);

  // Every change is measured and compiled by the server, a beat after the last one.
  const draftJson = draft ? JSON.stringify(draft) : '';
  const dirty = Boolean(draft) && draftJson !== saved;
  useEffect(() => {
    if (!draft || !dirty) return undefined;
    const timer = window.setTimeout(() => {
      api.checkTheme(draft)
        .then((result) => { setCheck(result); setCheckError(null); })
        .catch((cause: ApiError) => setCheckError(cause.message));
    }, 250);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftJson]);

  useUnsaved(dirty, `the theme “${draft?.name ?? 'theme'}”`);

  const boards = dashboards.filter((board) => isWindowBoard(board) && board.published);
  const board = boards.find((entry) => entry.id === boardId) ?? previewBoard(dashboards);

  const back = (
    <a className="hda-back" href="#/design/themes" onClick={(event) => { if (event.metaKey || event.ctrlKey) return; event.preventDefault(); go('themes'); }}>
      <ArrowLeft className="hda-flip-rtl" aria-hidden="true" />{t('admin.themes.editor.themes')}
    </a>
  );
  if (missing) {
    return <div className="hda-object">{back}<Status status={{ tone: 'error', message: missing }} /></div>;
  }
  if (!detail || !draft) return <p className="hda-empty">{t('admin.themes.editor.loading')}</p>;

  const readOnly = detail.shipped;
  const contrast = check?.contrast ?? detail.contrast;
  const original = detail.origin?.original_name ?? null;

  const patch = (change: (next: ThemeFile) => void) => {
    const next = structuredClone(draft);
    change(next);
    setDraft(next);
    setFix(null);
  };
  const setColour = (key: string, value: string) => patch((next) => {
    (next.tokens.stages[stage] as Record<string, unknown>)[key] = value;
  });
  const setHue = (key: string, value: string) => patch((next) => {
    next.tokens.stages[stage].hues = { ...next.tokens.stages[stage].hues, [key]: value };
  });

  const save = async () => {
    setSaving(true);
    setFeedback({ tone: 'busy', message: t('admin.themes.editor.saving') });
    try {
      const result = await api.saveTheme(draft);
      setDetail(result);
      setDraft(result.theme);
      setSaved(JSON.stringify(result.theme));
      const reloaded = result.panels_reloaded ?? 0;
      setFeedback({ tone: 'ok', message: reloaded === 0 ? t('admin.themes.editor.saved') : t('admin.themes.editor.savedReloads', { count: reloaded }) });
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    } finally {
      setSaving(false);
    }
  };

  const customise = async () => {
    try {
      const made = await api.forkTheme(detail.theme.id);
      go(`themes/edit/${made.theme.id}`);
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  };

  const revertToOriginal = async () => {
    if (!(await confirmDialog({
      title: t('admin.themes.editor.revertTitle', { name: draft.name, original: original ?? '' }),
      body: t('admin.themes.editor.revertBody', { original: original ?? '' }),
      action: t('admin.themes.editor.revert'),
    }))) return;
    try {
      const result = await api.revertThemeToOriginal(draft.id);
      setDetail(result);
      setDraft(result.theme);
      setSaved(JSON.stringify(result.theme));
      setCheck({ contrast: result.contrast, compiled: result.compiled });
      setFeedback({ tone: 'ok', message: t('admin.themes.editor.matchesAgain', { name: result.theme.name, original: original ?? '' }) });
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  };

  const remove = async () => {
    if (!(await confirmDialog({ title: t('admin.themes.editor.deleteTitle', { name: draft.name }), body: t('admin.themes.editor.deleteBody'), action: t('admin.themes.editor.deleteAction') }))) return;
    try {
      await api.deleteTheme(draft.id);
      setSaved(draftJson);
      // After the render that clears the unsaved mark, so leaving does not ask.
      window.setTimeout(() => go('themes'), 0);
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  };

  const askFix = async () => {
    setFeedback({ tone: 'busy', message: t('admin.themes.editor.finding') });
    try {
      setFix(await api.fixThemeContrast(draft));
      setFeedback(null);
    } catch (cause) {
      setFeedback({ tone: 'error', message: (cause as ApiError).message });
    }
  };

  const failsFor = (token: string) => contrast.pairs.some((pair) => pair.stage === stage && pair.token === token && !pair.ok);
  const s = draft.tokens.stages[stage];
  const failing = contrast.pairs.filter((pair) => !pair.ok).length;

  return (
    <div className="hda-object hda-tedit">
      {back}
      <header className="hda-objhead">
        <h1 className="hda-h1 hda-objhead__name">{draft.name}</h1>
        {readOnly ? <Chip tone="plain">{t('admin.themes.editor.builtIn')}</Chip> : dirty ? <Chip tone="warn">{t('admin.themes.editor.notSaved')}</Chip> : null}
        <span className="hda-objhead__actions">
          {readOnly ? (
            <Button variant="primary" onClick={() => void customise()}>{t('admin.themes.editor.customize')}</Button>
          ) : (
            <>
              <Button
                variant="primary"
                state={saving ? 'loading' : 'idle'}
                disabled={!dirty || saving || !contrast.ok || Boolean(checkError)}
                aria-describedby={!contrast.ok ? 'hda-tedit-blocked' : undefined}
                onClick={() => void save()}
              >
                {saving ? t('admin.themes.editor.saving') : t('admin.themes.editor.save')}
              </Button>
              <RowMenu
                name={draft.name}
                actions={[
                  ...(original ? [
                    { label: t('admin.themes.editor.compare'), onSelect: () => go(`themes/edit/${draft.id}/compare`) },
                    { label: t('admin.themes.editor.revert'), onSelect: () => void revertToOriginal() },
                  ] : []),
                  { label: t('admin.themes.editor.delete'), onSelect: () => void remove(), danger: true },
                ]}
              />
            </>
          )}
        </span>
      </header>
      <p className="hda-object__kind">
        {readOnly
          ? t('admin.themes.editor.builtInNote')
          : original ? t('admin.themes.editor.yourCopy', { original }) : t('admin.themes.editor.yourTheme')}
      </p>
      {detail.origin?.original_changed ? (
        <Note tone="accent">
          {t('admin.themes.editor.originalChanged', { original: original ?? '' })}
        </Note>
      ) : null}
      <Status status={feedback} />
      {!contrast.ok && !readOnly ? (
        <p className="hda-tedit__blocked" id="hda-tedit-blocked">
          {t('admin.themes.editor.blocked', { count: failing })}
        </p>
      ) : null}
      {checkError ? <Status status={{ tone: 'error', message: checkError }} /> : null}

      {compare && original ? <Compare id={draft.id} original={original} onClose={() => go(`themes/edit/${draft.id}`)} /> : null}

      <div className="hda-tedit__split">
        <div className="hda-tedit__form">
          {!readOnly ? (
            <section className="hda-tedit__section" aria-labelledby="hda-tedit-name">
              <h2 className="hda-h2" id="hda-tedit-name">{t('admin.themes.editor.nameAndDescription')}</h2>
              <Field label={t('admin.themes.editor.name')}>
                <Input value={draft.name} maxLength={60} onChange={(event) => { const name = event.target.value; patch((next) => { next.name = name; }); }} />
              </Field>
              <Field label={t('admin.themes.editor.description')} hint={t('admin.themes.editor.descriptionHint')}>
                <Input value={draft.description ?? ''} maxLength={300} onChange={(event) => { const text = event.target.value; patch((next) => { next.description = text; }); }} />
              </Field>
            </section>
          ) : null}

          <section className="hda-tedit__section" aria-labelledby="hda-tedit-colours">
            <div className="hda-tedit__sechead">
              <h2 className="hda-h2" id="hda-tedit-colours">{t('admin.themes.editor.colors')}</h2>
              <Segmented
                label={t('admin.themes.editor.colorsFor')}
                value={stage}
                onChange={setStage}
                options={THEME_STAGES.map((value) => ({ value, label: STAGE_WORDS[value] }))}
              />
            </div>
            <p className="hda-field__hint">
              {stage === 'night'
                ? t('admin.themes.editor.nightNote')
                : stage === 'resting'
                  ? t('admin.themes.editor.restingNote')
                  : t('admin.themes.editor.derivedNote')}
            </p>
            <ColourList
              keys={MAIN_COLOURS.map((key) => key)}
              readOnly={readOnly}
              failsFor={failsFor}
              onChange={setColour}
              resolve={(key) => (key === 'accent_text' ? (s.accent_text ?? s.accent) : (s[key] as string))}
            />
            {MORE_COLOURS.some((key) => s[key]) ? (
              <details className="hda-tedit__more">
                <summary>{t('admin.themes.editor.ownColors')}</summary>
                <ColourList
                  keys={MORE_COLOURS.filter((key) => s[key])}
                  readOnly={readOnly}
                  failsFor={failsFor}
                  onChange={setColour}
                  resolve={(key) => s[key] as string}
                />
              </details>
            ) : null}
            <details className="hda-tedit__more">
              <summary>{t('admin.themes.editor.hueColors')}</summary>
              <ColourList
                keys={Object.keys(HUE_WORDS)}
                readOnly={readOnly}
                failsFor={(key) => failsFor(`hues.${key}`)}
                onChange={setHue}
                label={(key) => HUE_WORDS[key] ?? key}
                resolve={(key) => s.hues[key as keyof typeof s.hues]}
              />
            </details>
          </section>

          <section className="hda-tedit__section" aria-labelledby="hda-tedit-type">
            <h2 className="hda-h2" id="hda-tedit-type">{t('admin.themes.editor.typeAndShape')}</h2>
            <div className="hda-form">
              <Row label={t('admin.themes.type.body')} htmlFor="hda-tedit-body">
                <Select id="hda-tedit-body" disabled={readOnly} value={draft.tokens.type.body} onChange={(event) => { const v = event.target.value; patch((next) => { next.tokens.type.body = v; }); }}>
                  {FONTS.map((font) => <option key={font.value} value={font.value}>{font.label}</option>)}
                </Select>
              </Row>
              <Row label={t('admin.themes.type.display')} htmlFor="hda-tedit-display">
                <Select id="hda-tedit-display" disabled={readOnly} value={draft.tokens.type.display} onChange={(event) => { const v = event.target.value; patch((next) => { next.tokens.type.display = v; }); }}>
                  {FONTS.map((font) => <option key={font.value} value={font.value}>{font.label}</option>)}
                </Select>
              </Row>
              <Slider label={t('admin.themes.type.displayWeight')} min={100} max={900} step={10} value={draft.tokens.type.display_weight} readOnly={readOnly}
                said={(v) => String(v)} onChange={(v) => patch((next) => { next.tokens.type.display_weight = v; })} />
              <Slider label={t('admin.themes.type.displayTracking')} min={-0.1} max={0.05} step={0.005} value={draft.tokens.type.display_tracking} readOnly={readOnly}
                said={(v) => (v === 0 ? t('admin.themes.value.none') : v < 0 ? t('admin.themes.editor.tighter', { percent: Math.round(-v * 1000) / 10 }) : t('admin.themes.editor.looser', { percent: Math.round(v * 1000) / 10 }))}
                onChange={(v) => patch((next) => { next.tokens.type.display_tracking = Math.round(v * 1000) / 1000; })} />
              <Slider label={t('admin.themes.switchName.typeScale')} min={0.85} max={1.5} step={0.05} value={draft.tokens.switches.type_scale} readOnly={readOnly}
                said={(v) => `${Math.round(v * 100)}%`} onChange={(v) => patch((next) => { next.tokens.switches.type_scale = Math.round(v * 100) / 100; })} />
              <Row label={t('admin.themes.editor.spacing')}>
                <Segmented label={t('admin.themes.editor.spacing')} value={draft.tokens.density} options={DENSITY.map((o) => ({ ...o, disabled: readOnly }))}
                  onChange={(v) => patch((next) => { next.tokens.density = v as ThemeFile['tokens']['density']; })} />
              </Row>
              <Slider label={t('admin.themes.editor.corners')} min={0} max={32} step={1} value={draft.tokens.radius.tile} readOnly={readOnly}
                said={(v) => (v === 0 ? t('admin.themes.editor.square') : `${v} px`)}
                onChange={(v) => patch((next) => { next.tokens.radius = { tile: v }; })} />
              <Row label={t('admin.themes.editor.motion')}>
                <Segmented label={t('admin.themes.editor.motion')} value={draft.tokens.motion} options={MOTION.map((o) => ({ ...o, disabled: readOnly }))}
                  onChange={(v) => patch((next) => { next.tokens.motion = v as ThemeFile['tokens']['motion']; })} />
              </Row>
            </div>
          </section>

          <section className="hda-tedit__section" aria-labelledby="hda-tedit-details">
            <h2 className="hda-h2" id="hda-tedit-details">{t('admin.themes.editor.details')}</h2>
            <div className="hda-form">
              <Slider label={t('admin.themes.switchName.tileTint')} min={0} max={40} step={1} value={draft.tokens.switches.tile_tint} readOnly={readOnly}
                said={(v) => (v === 0 ? t('admin.themes.value.none') : `${v}%`)} onChange={(v) => patch((next) => { next.tokens.switches.tile_tint = v; })} />
              <Slider label={t('admin.themes.switchName.borderWidth')} min={0} max={4} step={0.5} value={draft.tokens.switches.border_width} readOnly={readOnly}
                said={(v) => (v === 0 ? t('admin.themes.value.none') : `${v} px`)} onChange={(v) => patch((next) => { next.tokens.switches.border_width = v; })} />
              <Row label={t('admin.themes.switchName.valueText')}>
                <Segmented label={t('admin.themes.switchName.valueText')} value={draft.tokens.switches.value_text} options={VALUE_TEXT.map((o) => ({ ...o, disabled: readOnly }))}
                  onChange={(v) => patch((next) => { next.tokens.switches.value_text = v as 'hue' | 'dim' | 'ink'; })} />
              </Row>
              <Row label={t('admin.themes.switchName.iconDisc')}>
                <Switch label={t('admin.themes.switchName.iconDisc')} disabled={readOnly} checked={draft.tokens.switches.icon_disc}
                  onChange={(v) => patch((next) => { next.tokens.switches.icon_disc = v; })} />
              </Row>
            </div>
          </section>

          <section className="hda-tedit__section" aria-labelledby="hda-tedit-structure">
            <h2 className="hda-h2" id="hda-tedit-structure">{t('admin.themes.editor.structure')}</h2>
            <div className="hda-form">
              {AXES.map((axis) => (
                <Row key={axis.key} label={axis.label} hint={axis.hint}>
                  <Segmented
                    label={axis.label}
                    value={String(draft.variants[axis.key] ?? axis.options[0]!.value)}
                    options={axis.options.map((o) => ({ ...o, disabled: readOnly }))}
                    onChange={(v) => patch((next) => { next.variants[axis.key] = v; })}
                  />
                </Row>
              ))}
              {AXIS_SWITCHES.map((axis) => (
                <Row key={axis.key} label={axis.label}>
                  <Switch label={axis.label} disabled={readOnly} checked={Boolean(draft.variants[axis.key])}
                    onChange={(v) => patch((next) => { next.variants[axis.key] = v; })} />
                </Row>
              ))}
            </div>
          </section>

          <ContrastPanel contrast={contrast} readOnly={readOnly} fix={fix} onFix={() => void askFix()}
            onApplyFix={() => { if (fix) { setDraft(fix.theme); setFix(null); } }} onDropFix={() => setFix(null)} />
        </div>

        <aside className="hda-tedit__preview" aria-label={t('admin.themes.editor.preview')}>
          <Segmented label={t('admin.themes.editor.device')} value={device} onChange={setDevice} options={DEVICES} />
          <div className="hda-tedit__frame" data-device={device}>
            {board ? (
              <DevicePreview
                boardId={board.id}
                kind={device}
                stage={stage}
                theme="draft"
                draft={check?.compiled ?? detail.compiled}
                title={t('admin.themes.editor.previewTitle', { theme: draft.name, board: board.name })}
              />
            ) : (
              <Note>{t('admin.themes.editor.publishBoard')}</Note>
            )}
          </div>
          <StageStrip value={stage} onChange={(next) => setStage(next as ThemeStage)} label={t('admin.themes.editor.stage')} resting />
          {boards.length > 1 ? (
            <Select aria-label={t('admin.themes.editor.boardPreview')} value={board?.id ?? ''} onChange={(event) => setBoardId(event.target.value)}>
              {boards.map((entry) => <option key={entry.id} value={entry.id}>{t('admin.themes.showingLive', { name: entry.name })}</option>)}
            </Select>
          ) : board ? <p className="hda-field__hint">{t('admin.themes.showingLiveHint', { name: board.name })}</p> : null}
        </aside>
      </div>
    </div>
  );
}

function Row({ label, hint, htmlFor, children }: { label: string; hint?: string; htmlFor?: string; children: React.ReactNode }) {
  return (
    <div className="hda-frow">
      {htmlFor ? <label className="hda-frow__label" htmlFor={htmlFor}>{label}</label> : <span className="hda-frow__label">{label}</span>}
      <div className="hda-frow__control">
        {children}
        {hint ? <p className="hda-frow__from">{hint}</p> : null}
      </div>
    </div>
  );
}

function Slider({ label, min, max, step, value, said, onChange, readOnly }: {
  label: string; min: number; max: number; step: number; value: number;
  said: (value: number) => string; onChange: (value: number) => void; readOnly: boolean;
}) {
  const id = `hda-tedit-${label.toLowerCase().replace(/[^a-z]+/g, '-')}`;
  return (
    <div className="hda-frow">
      <label className="hda-frow__label" htmlFor={id}>{label}</label>
      <div className="hda-frow__control hda-tedit__slider">
        <input id={id} type="range" min={min} max={max} step={step} value={value} disabled={readOnly}
          aria-valuetext={said(value)} onChange={(event) => onChange(Number(event.target.value))} />
        <output htmlFor={id}>{said(value)}</output>
      </div>
    </div>
  );
}

/** A stage's colors: each a swatch and its name, opened to its three sliders. */
function ColourList({ keys, readOnly, failsFor, onChange, resolve, label = colourWords }: {
  keys: string[];
  readOnly: boolean;
  failsFor: (key: string) => boolean;
  onChange: (key: string, value: string) => void;
  resolve: (key: string) => string;
  label?: (key: string) => string;
}) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <ul className="hda-colours">
      {keys.map((key) => {
        const value = resolve(key);
        const isOpen = open === key && !readOnly;
        const fails = failsFor(key);
        const name = label(key);
        const panel = `hda-colour-${key}`;
        return (
          <li key={key} className="hda-colour" data-open={isOpen || undefined}>
            {readOnly ? (
              <div className="hda-colour__head">
                <span className="hda-colour__swatch" style={{ background: value }} aria-hidden="true" />
                <span className="hda-colour__name">{name}</span>
                {fails ? <span className="hda-colour__fails"><AlertCircle aria-hidden="true" />{t('admin.themes.editor.hardToRead')}</span> : null}
              </div>
            ) : (
              <button type="button" className="hda-colour__head" aria-expanded={isOpen} aria-controls={panel} onClick={() => setOpen(isOpen ? null : key)}>
                <span className="hda-colour__swatch" style={{ background: value }} aria-hidden="true" />
                <span className="hda-colour__name">{name}</span>
                {fails ? <span className="hda-colour__fails"><AlertCircle aria-hidden="true" />{t('admin.themes.editor.hardToRead')}</span> : null}
                <span className="hda-colour__edit">{t(isOpen ? 'admin.themes.editor.done' : 'admin.themes.editor.change')}</span>
              </button>
            )}
            {isOpen ? (
              <div className="hda-colour__sliders" id={panel} role="group" aria-label={name}>
                <Channel name={name} value={value} channel="l" onChange={(next) => onChange(key, next)} />
                <Channel name={name} value={value} channel="c" onChange={(next) => onChange(key, next)} />
                <Channel name={name} value={value} channel="h" onChange={(next) => onChange(key, next)} />
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

const CHANNEL = {
  l: { label: 'admin.themes.editor.lightness', min: 0, max: 100, step: 0.5, said: (v: number) => `${Math.round(v * 10) / 10}%` },
  c: { label: 'admin.themes.editor.chroma', min: 0, max: 0.4, step: 0.002, said: (v: number) => (v < 0.005 ? t('admin.themes.editor.gray') : v.toFixed(3)) },
  h: { label: 'admin.themes.editor.hue', min: 0, max: 360, step: 1, said: (v: number) => `${Math.round(v)}°` },
} as const;

function Channel({ name, value, channel, onChange }: { name: string; value: string; channel: 'l' | 'c' | 'h'; onChange: (value: string) => void }) {
  const spec = CHANNEL[channel];
  const parsed = parseOklch(value) ?? { l: 50, c: 0, h: 0, a: 1 };
  const current = parsed[channel];
  return (
    <label className="hda-channel">
      <span className="hda-channel__label">{t(spec.label)}</span>
      <input
        type="range"
        min={spec.min}
        max={spec.max}
        step={spec.step}
        value={current}
        aria-label={t('admin.themes.editor.channelLabel', { name, channel: t(spec.label).toLowerCase() })}
        aria-valuetext={spec.said(current)}
        style={{ ['--track' as string]: channelTrack(value, channel) }}
        onChange={(event) => onChange(withChannel(value, channel, Number(event.target.value)))}
      />
      <output>{spec.said(current)}</output>
    </label>
  );
}

function ContrastPanel({ contrast, readOnly, fix, onFix, onApplyFix, onDropFix }: {
  contrast: ContrastReport;
  readOnly: boolean;
  fix: Fix | null;
  onFix: () => void;
  onApplyFix: () => void;
  onDropFix: () => void;
}) {
  const byStage = useMemo(() => THEME_STAGES.map((stage) => ({
    stage, pairs: contrast.pairs.filter((pair) => pair.stage === stage),
  })).filter((group) => group.pairs.length), [contrast]);
  const fixRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => { if (fix) fixRef.current?.focus(); }, [fix]);
  return (
    <section className="hda-tedit__section" aria-labelledby="hda-tedit-contrast">
      <div className="hda-tedit__sechead">
        <h2 className="hda-h2" id="hda-tedit-contrast">{t('admin.themes.editor.canRead')}</h2>
        {!contrast.ok && !readOnly && !fix ? <Button size="sm" onClick={onFix}>{t('admin.themes.editor.fixContrast')}</Button> : null}
      </div>
      <p className="hda-field__hint">
        {t('admin.themes.editor.contrastRule')}
      </p>
      {fix ? (
        <div className="hda-fix" ref={fixRef} tabIndex={-1} aria-labelledby="hda-fix-title">
          <h3 className="hda-h3" id="hda-fix-title">
            {fix.moves.length === 0 ? t('admin.themes.editor.nothingMoved') : t('admin.themes.editor.fixChanges', { count: fix.moves.length })}
          </h3>
          <ul className="hda-fix__moves">
            {fix.moves.map((move) => (
              <li key={`${move.stage}-${move.token}`}>
                <span className="hda-fix__what">{STAGE_WORDS[move.stage]}: {tokenWords(move.token)}</span>
                <span className="hda-fix__swatch" style={{ background: move.before }} aria-hidden="true" />
                <span className="hda-fix__l">{lightness(move.before)}</span>
                <span aria-hidden="true">{t('admin.themes.editor.moveTo')}</span>
                <span className="hda-fix__swatch" style={{ background: move.after }} aria-hidden="true" />
                <span className="hda-fix__l">{lightness(move.after)}</span>
                <span className="hda-sr-only">{t('admin.themes.lightnessMove', { from: lightness(move.before), to: lightness(move.after) })}</span>
              </li>
            ))}
          </ul>
          {!fix.contrast.ok ? (
            <p className="hda-field__hint">{t('admin.themes.editor.stillFail')}</p>
          ) : null}
          <div className="hda-row gap-xs">
            <Button size="sm" variant="primary" onClick={onApplyFix} disabled={fix.moves.length === 0}>{t('admin.themes.editor.useColors')}</Button>
            <Button size="sm" variant="quiet" onClick={onDropFix}>{t('admin.themes.editor.keepMine')}</Button>
          </div>
        </div>
      ) : null}
      {byStage.map((group) => (
        <div key={group.stage} className="hda-pairs">
          <h3 className="hda-h3">{STAGE_WORDS[group.stage]}</h3>
          <ul className="hda-pairs__list">
            {group.pairs.map((pair, index) => <PairRow key={`${pair.name}-${index}`} pair={pair} />)}
          </ul>
        </div>
      ))}
    </section>
  );
}

function lightness(value: string): string {
  const parsed = parseOklch(value);
  return parsed ? `${Math.round(parsed.l * 10) / 10}%` : value;
}

function PairRow({ pair }: { pair: ContrastPair }) {
  const brightness = /brighter/.test(pair.name);
  const said = brightness
    ? (pair.ok ? (pair.ratio > 69 ? t('admin.themes.editor.brightnessLimit', { percent: Math.round(pair.ratio) }) : `${Math.round(pair.ratio)}%`) : t('admin.themes.editor.brightnessOver', { percent: Math.round(pair.ratio) }))
    : pair.ok
      ? pair.warn ? t('admin.themes.editor.largeOnly', { ratio: pair.ratio.toFixed(1) }) : `${pair.ratio.toFixed(1)}:1`
      : t('admin.themes.editor.needs', { ratio: pair.ratio.toFixed(1), need: pair.need });
  return (
    <li className="hda-pair" data-ok={pair.ok ? (pair.warn ? 'warn' : 'yes') : 'no'}>
      {pair.ok ? <CheckIcon aria-hidden="true" /> : <AlertCircle aria-hidden="true" />}
      <span className="hda-pair__name">{pairWords(pair.name)}</span>
      <span className="hda-pair__ratio">{said}<span className="hda-sr-only">{t(pair.ok ? 'admin.themes.editor.passes' : 'admin.themes.editor.fails')}</span></span>
    </li>
  );
}

/** Compare with original: each change, in words, the original beside yours. */
function Compare({ id, original, onClose }: { id: string; original: string; onClose: () => void }) {
  const [changes, setChanges] = useState<Array<{ path: string; original: unknown; custom: unknown }> | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.compareTheme(id).then(({ changes: list }) => setChanges(list)).catch((cause: ApiError) => setError(cause.message));
  }, [id]);
  const shown = (value: unknown) => {
    const colour = typeof value === 'string' && parseOklch(value);
    return colour ? (
      <span className="hda-compare__value"><span className="hda-fix__swatch" style={{ background: value as string }} aria-hidden="true" />{lightness(value as string)}</span>
    ) : <span className="hda-compare__value">{valueWords(value)}</span>;
  };
  return (
    <section className="hda-compare" aria-labelledby="hda-compare-title">
      <div className="hda-tedit__sechead">
        <h2 className="hda-h2" id="hda-compare-title">{t('admin.themes.comparedWith', { name: original })}</h2>
        <Button size="sm" variant="quiet" onClick={onClose}>{t('admin.themes.editor.close')}</Button>
      </div>
      {error ? <Status status={{ tone: 'error', message: error }} /> : null}
      {changes === null && !error ? <p className="hda-empty">{t('admin.themes.editor.comparing')}</p> : null}
      {changes?.length === 0 ? <p className="hda-empty" data-nothing-to-do="">{t('admin.themes.matches', { name: original })}</p> : null}
      {changes?.length ? (
        <table className="hda-compare__table">
          <thead><tr><th scope="col">{t('admin.themes.editor.colWhat')}</th><th scope="col">{original}</th><th scope="col">{t('admin.themes.editor.colYours')}</th></tr></thead>
          <tbody>
            {changes.map((change) => (
              <tr key={change.path}>
                <th scope="row">{changeWords(change.path)}</th>
                <td>{shown(change.original)}</td>
                <td>{shown(change.custom)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
