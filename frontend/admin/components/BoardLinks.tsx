/**
 * Custom links (#339), in the board editor's Settings: pages the board's ⋮
 * menu opens full screen with a close button in the corner (a Home Assistant
 * app's own page, or any site). Add, edit, reorder and remove them; pick one
 * from Home Assistant's sidebar or type any address. Each is off on Kid and
 * Guest screens until ticked for them.
 *
 * The result is `dashboard.links` (src/core/custom-links.js), saved and
 * published with the board through the editor's one `commit`. The address is
 * checked here as the server checks it (http or https only, never
 * javascript: or data:, no name, password or token in it), so a bad one is
 * said beside its field instead of after Save.
 *
 * A link can also show on the board itself (#398): as a tile, or as a page of
 * the board of its own (src/pages/window-web.js), loaded again as often as
 * chosen. Some sites refuse to be shown inside another page; kept as a tile
 * or a page, the server reads the site's own answer first (backend
 * api/custom_links.py `check`), and a refusal is said here plainly with the
 * menu offered instead. Homeframe never goes around it.
 */

import { useState } from 'react';
import { ArrowDown, ArrowUp, Pencil, Trash2 } from 'lucide-react';

import { api, type HaPanel } from '../api';
import type { CustomLink, Dashboard, LinkIcon, LinkShow } from '../types';
import { LINK_ICONS, LINK_LABEL_MAX, LINK_REFRESHES, LINK_SHOWS, LINK_URL_MAX, MAX_FRAMED, MAX_LINKS, linkUrlProblem } from '../../src/core/custom-links.js';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { FeatureGate } from './features/FeatureGate';
import { HelpLink } from './help/HelpSheet';
import { Section } from './Shell';
import { Button, Check, Chip, Field, Input, Note, RowForm, Select } from './ui/ad';
import { useUnsaved } from '../hooks/useUnsavedGuard';

type Draft = { label: string; url: string; icon: LinkIcon | ''; kids: boolean; guests: boolean; show: LinkShow; refresh: number };
const EMPTY: Draft = { label: '', url: '', icon: '', kids: false, guests: false, show: 'menu', refresh: 0 };
/** The server's answer for the site being kept as a tile or a page: refused, or still asking. */
type Check = 'checking' | 'refused' | null;

/** A new link's id: from its name, unique on the board. */
export function linkId(label: string, taken: string[]): string {
  const base = label.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 24) || 'link';
  let id = /^[a-z0-9]/.test(base) ? base : `link-${base}`;
  for (let n = 2; taken.includes(id); n += 1) id = `${base.slice(0, 24)}-${n}`;
  return id;
}

export function BoardLinks({ dashboard, onChange }: {
  dashboard: Dashboard;
  /** The board's new links, through the editor's commit. */
  onChange: (links: CustomLink[]) => void;
}) {
  return (
    <Section
      className="hda-section--pane"
      id="board-links"
      title={t('admin.customLinks.title')}
      hint={<>{t('admin.customLinks.hint')} <HelpLink article="custom-links">{t('admin.customLinks.help')}</HelpLink></>}
    >
      <FeatureGate feature="custom_links">
        <LinksEditor links={dashboard.links ?? []} onChange={onChange} />
      </FeatureGate>
    </Section>
  );
}

function LinksEditor({ links, onChange }: { links: CustomLink[]; onChange: (links: CustomLink[]) => void }) {
  // null: Add; a number: that link's Edit; undefined: no form open.
  const [editing, setEditing] = useState<number | null | undefined>(undefined);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [touched, setTouched] = useState(false);
  const [said, setSaid] = useState('');
  const [panels, setPanels] = useState<HaPanel[] | 'loading' | 'failed' | null>(null);
  const [check, setCheck] = useState<Check>(null);
  const open = editing !== undefined;
  const original = typeof editing === 'number' ? links[editing] : undefined;
  const changed = open && (original
    ? draft.label !== original.label || draft.url !== original.url || (draft.icon || null) !== (original.icon ?? null)
      || draft.kids !== Boolean(original.kids) || draft.guests !== Boolean(original.guests)
      || draft.show !== (original.show ?? 'menu') || draft.refresh !== (original.refresh ?? 0)
    : draft.label.trim() !== '' || draft.url.trim() !== '');
  useUnsaved(Boolean(changed), t('admin.customLinks.unsaved'));

  const nameOf = (link: CustomLink) => isolate(link.label);
  const start = (index: number | null) => {
    const link = index === null ? undefined : links[index];
    setDraft(link ? {
      label: link.label, url: link.url, icon: link.icon ?? '', kids: Boolean(link.kids), guests: Boolean(link.guests),
      show: link.show ?? 'menu', refresh: link.refresh ?? 0,
    } : EMPTY);
    setTouched(false);
    setCheck(null);
    setEditing(index);
  };
  const close = () => { setEditing(undefined); setDraft(EMPTY); setTouched(false); setCheck(null); };
  const move = (index: number, by: number) => {
    const to = index + by;
    if (to < 0 || to >= links.length) return;
    const next = [...links];
    const [link] = next.splice(index, 1);
    next.splice(to, 0, link!);
    onChange(next);
    setSaid(t('admin.customLinks.movedSaid', { name: nameOf(link!), position: to + 1, count: links.length }));
  };
  const remove = (index: number) => {
    const link = links[index]!;
    onChange(links.filter((_, at) => at !== index));
    if (editing === index) close();
    setSaid(t('admin.customLinks.removedSaid', { name: nameOf(link) }));
  };

  const problem = linkUrlProblem(draft.url);
  const noName = !draft.label.trim();
  // A tile or a page is a whole site on the screen: a few per board.
  const framedElsewhere = links.filter((link, at) => at !== editing && (link.show ?? 'menu') !== 'menu').length;
  const tooFramed = draft.show !== 'menu' && framedElsewhere >= MAX_FRAMED;
  const keep = async (as: Draft = draft) => {
    setTouched(true);
    if (problem || noName || check === 'checking' || (as.show !== 'menu' && framedElsewhere >= MAX_FRAMED)) return;
    // On the board itself: the site's own answer first. Late or unsure, the screen tries it.
    if (as.show !== 'menu') {
      setCheck('checking');
      let frames: boolean | null = null;
      try {
        frames = (await api.linkCheck(as.url.trim(), globalThis.location?.origin ?? null)).frames;
      } catch {
        frames = null;
      }
      if (frames === false) {
        setCheck('refused');
        return;
      }
    }
    setCheck(null);
    const label = as.label.trim().replace(/\s+/g, ' ').slice(0, LINK_LABEL_MAX);
    const others = links.filter((_, at) => at !== editing).map((link) => link.id);
    const made: CustomLink = {
      id: original?.id ?? linkId(label, others),
      label,
      url: as.url.trim(),
      icon: as.icon || null,
      kids: as.kids,
      guests: as.guests,
      ...(as.show !== 'menu' ? { show: as.show, refresh: as.refresh } : {}),
    };
    onChange(typeof editing === 'number' ? links.map((link, at) => (at === editing ? made : link)) : [...links, made]);
    setSaid(t(typeof editing === 'number' ? 'admin.customLinks.updatedSaid' : 'admin.customLinks.addedSaid', { name: isolate(label) }));
    close();
  };
  const loadPanels = async () => {
    setPanels('loading');
    try {
      setPanels((await api.haPanels()).panels);
    } catch {
      setPanels('failed');
    }
  };
  const full = links.length >= MAX_LINKS;

  return (
    <div className="grid gap-sm">
      <p className="sr-only" role="status" aria-live="polite">{said}</p>
      {links.length ? (
        <ol className="m-0 grid list-none gap-xs p-0" aria-label={t('admin.customLinks.list')}>
          {links.map((link, index) => (
            <li key={link.id} className="flex flex-wrap items-center gap-xs rounded-md border border-rule p-sm">
              <div className="grid min-w-0 flex-1 gap-3xs">
                <span className="font-medium">{link.label}</span>
                <span className="min-w-0 truncate text-sm text-ink-2" dir="ltr">{link.url}</span>
              </div>
              {link.show === 'tile' || link.show === 'page' ? <Chip>{t(`admin.customLinks.on.${link.show}`)}</Chip> : null}
              {link.kids ? <Chip>{t('admin.customLinks.onKids')}</Chip> : null}
              {link.guests ? <Chip>{t('admin.customLinks.onGuests')}</Chip> : null}
              <Button size="tiny" variant="quiet" icon aria-label={t('admin.customLinks.edit', { name: nameOf(link) })} onClick={() => start(index)}>
                <Pencil aria-hidden="true" size={16} />
              </Button>
              <Button size="tiny" variant="quiet" icon aria-label={t('admin.customLinks.up', { name: nameOf(link) })} disabled={index === 0} onClick={() => move(index, -1)}>
                <ArrowUp aria-hidden="true" size={16} />
              </Button>
              <Button size="tiny" variant="quiet" icon aria-label={t('admin.customLinks.down', { name: nameOf(link) })} disabled={index === links.length - 1} onClick={() => move(index, 1)}>
                <ArrowDown aria-hidden="true" size={16} />
              </Button>
              <Button size="tiny" variant="quiet" icon aria-label={t('admin.customLinks.remove', { name: nameOf(link) })} onClick={() => remove(index)}>
                <Trash2 aria-hidden="true" size={16} />
              </Button>
            </li>
          ))}
        </ol>
      ) : (
        <p className="m-0 text-sm text-ink-2">{t('admin.customLinks.empty')}</p>
      )}

      {open ? (
        <RowForm
          reveal
          inset
          title={original ? t('admin.customLinks.editTitle', { name: nameOf(original) }) : t('admin.customLinks.addTitle')}
          hint={t('admin.customLinks.formHint')}
          data-link-form=""
        >
          {original ? null : (
            <div className="grid gap-2xs">
              {panels === null ? (
                <div><Button size="sm" variant="quiet" onClick={() => void loadPanels()}>{t('admin.customLinks.fromHa')}</Button></div>
              ) : panels === 'loading' ? (
                <p className="m-0 text-sm text-ink-2" role="status">{t('admin.customLinks.fromHa.loading')}</p>
              ) : panels === 'failed' ? (
                <p className="m-0 text-sm text-ink-2" role="status">{t('admin.customLinks.fromHa.failed')}</p>
              ) : panels.length === 0 ? (
                <p className="m-0 text-sm text-ink-2" role="status">{t('admin.customLinks.fromHa.none')}</p>
              ) : (
                <Field label={t('admin.customLinks.fromHa')} hint={t('admin.customLinks.fromHa.hint')}>
                  <Select
                    value=""
                    onChange={(event) => {
                      const panel = panels.find((one) => one.path === event.target.value);
                      if (panel) setDraft((now) => ({ ...now, label: panel.title.slice(0, LINK_LABEL_MAX), url: panel.url }));
                    }}
                  >
                    <option value="">{t('admin.customLinks.fromHa.pick')}</option>
                    {panels.map((panel) => <option key={panel.path} value={panel.path}>{panel.title}</option>)}
                  </Select>
                </Field>
              )}
            </div>
          )}
          <div className="hda-fields hda-fields--pair">
            <Field label={t('admin.customLinks.label')} error={touched && noName ? t('admin.customLinks.noName') : undefined}>
              <Input
                value={draft.label}
                maxLength={LINK_LABEL_MAX}
                onChange={(event) => setDraft({ ...draft, label: event.target.value })}
              />
            </Field>
            <Field label={t('admin.customLinks.icon')}>
              <Select value={draft.icon} onChange={(event) => setDraft({ ...draft, icon: event.target.value as LinkIcon | '' })}>
                <option value="">{t('admin.customLinks.icon.default')}</option>
                {(LINK_ICONS as LinkIcon[]).filter((icon) => icon !== 'link').map((icon) => (
                  <option key={icon} value={icon}>{t(`admin.customLinks.icon.${icon}`)}</option>
                ))}
              </Select>
            </Field>
          </div>
          <Field
            label={t('admin.customLinks.url')}
            hint={t('admin.customLinks.urlHint')}
            error={touched && problem ? t(`admin.customLinks.bad.${problem}`) : undefined}
          >
            <Input
              mono
              type="url"
              inputMode="url"
              autoCapitalize="off"
              spellCheck={false}
              dir="ltr"
              value={draft.url}
              maxLength={LINK_URL_MAX}
              placeholder="https://"
              onChange={(event) => { setDraft({ ...draft, url: event.target.value }); setCheck(null); }}
            />
          </Field>
          <div className="hda-fields hda-fields--pair">
            <Field
              label={t('admin.customLinks.show')}
              hint={t('admin.customLinks.showHint')}
              error={touched && tooFramed ? t('admin.customLinks.framedFull', { count: MAX_FRAMED }) : undefined}
            >
              <Select
                value={draft.show}
                onChange={(event) => { setDraft({ ...draft, show: event.target.value as LinkShow }); setCheck(null); }}
              >
                {(LINK_SHOWS as LinkShow[]).map((show) => <option key={show} value={show}>{t(`admin.customLinks.show.${show}`)}</option>)}
              </Select>
            </Field>
            {draft.show !== 'menu' ? (
              <Field label={t('admin.customLinks.refresh')} hint={t('admin.customLinks.refreshHint')}>
                <Select value={String(draft.refresh)} onChange={(event) => setDraft({ ...draft, refresh: Number(event.target.value) })}>
                  {(LINK_REFRESHES as number[]).map((minutes) => (
                    <option key={minutes} value={String(minutes)}>{t(`admin.customLinks.refresh.${minutes}`)}</option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </div>
          {check === 'checking' ? (
            <p className="m-0 text-sm text-ink-2" role="status">{t('admin.customLinks.checking')}</p>
          ) : check === 'refused' ? (
            <div className="grid gap-2xs" data-link-refused="">
              <Note tone="alert">{t('admin.customLinks.refused')}</Note>
              <div>
                <Button size="sm" onClick={() => { const menu = { ...draft, show: 'menu' as LinkShow, refresh: 0 }; setDraft(menu); void keep(menu); }}>
                  {t('admin.customLinks.keepInMenu')}
                </Button>
              </div>
            </div>
          ) : null}
          <div className="grid gap-2xs">
            <Check label={t('admin.customLinks.kids')} checked={draft.kids} onChange={(event) => setDraft({ ...draft, kids: event.target.checked })} />
            <Check label={t('admin.customLinks.guests')} checked={draft.guests} onChange={(event) => setDraft({ ...draft, guests: event.target.checked })} />
            <p className="m-0 text-sm text-ink-2">{t('admin.customLinks.profilesHint')}</p>
          </div>
          <div className="flex flex-wrap items-center gap-xs">
            <Button size="sm" variant="primary" disabled={check === 'checking'} onClick={() => void keep()}>
              {original ? t('admin.customLinks.done') : t('admin.customLinks.addOne')}
            </Button>
            <Button size="sm" variant="quiet" onClick={close}>{t('admin.customLinks.cancel')}</Button>
          </div>
        </RowForm>
      ) : (
        <div className="flex flex-wrap items-center gap-xs">
          <Button size="sm" disabled={full} onClick={() => start(null)}>{t('admin.customLinks.add')}</Button>
          {full ? <span className="text-sm text-ink-2">{t('admin.customLinks.full', { count: MAX_LINKS })}</span> : null}
        </div>
      )}
      <Note>{t('admin.customLinks.frameNote')}</Note>
    </div>
  );
}
