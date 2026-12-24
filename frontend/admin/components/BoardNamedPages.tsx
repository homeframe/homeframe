/**
 * Named pages (#305), in the board editor's Arrange mode: split a board's
 * tiles into pages the household names (Home, Cameras, Kids, Sports), pick how
 * a screen moves between them (tabs along the foot or a rail down the side),
 * and add, rename, reorder and remove pages. Off by default: a board without
 * them is one page, drawn as before.
 *
 * The result is `dashboard.named_pages` (src/core/named-pages.js), a layer
 * beside the generated tiles like the arrangement, so changing the room's
 * tiles keeps it. A page holds the tiles it names by key; the first page also
 * holds every tile no other page names, so a tile new to the room is never
 * lost. Every change goes through the editor's one `commit`, and Arrange
 * mode's device frame shows it unsaved (BoardEditor.tsx).
 */

import { useState } from 'react';
import { ArrowDown, ArrowUp, Trash2 } from 'lucide-react';

import { resolveArrange } from '../../src/core/arrange.js';
import { MAX_NAMED_PAGES, PAGE_ICONS, PAGE_NAME_MAX, pageId } from '../../src/core/named-pages.js';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import type { ArrangeLayer, Dashboard, NamedPage, NamedPageIcon, NamedPages } from '../types';
import { arrangedRows, kindName, windowTiles } from './BoardArrange';
import { Button, Check, Input, Note, Segmented, Select } from './ui/ad';

type Nav = NamedPages['nav'];

/** What a tile is called here: its label, else what kind of tile it is (never an entity id). */
function tileName(tile: Record<string, unknown>, nth: number): string {
  const label = typeof tile.label === 'string' && tile.label.trim() ? tile.label.trim() : kindName(typeof tile.kind === 'string' ? tile.kind : undefined);
  return nth ? `${label} (${nth + 1})` : label;
}

export function BoardNamedPages({ dashboard, onChange }: {
  dashboard: Dashboard;
  /** The new named pages, through the editor's commit; null turns them off. */
  onChange: (named: NamedPages | null) => void;
}) {
  const named = dashboard.named_pages ?? null;
  const [said, setSaid] = useState('');
  const rows = arrangedRows(windowTiles(dashboard), resolveArrange(dashboard.arrange ?? null, null) as ArrangeLayer | null);
  const tiles = rows.map((row) => ({ key: row.key, name: tileName(row.tile, row.nth) }));

  if (!named || !named.pages.length) {
    return (
      <section className="grid gap-sm" aria-labelledby="named-pages-title">
        <div className="grid gap-2xs">
          <h3 id="named-pages-title" className="m-0 text-md font-semibold">{t('admin.namedPages.title')}</h3>
          <p className="m-0 text-sm text-ink-2">{t('admin.namedPages.hint')}</p>
        </div>
        <p className="sr-only" role="status" aria-live="polite">{said}</p>
        <div>
          <Button
            size="sm"
            disabled={!tiles.length}
            onClick={() => {
              const home = t('admin.namedPages.home');
              const next = t('admin.namedPages.newName');
              const first = pageId(home);
              onChange({
                nav: 'tabs',
                pages: [
                  { id: first, name: home, icon: 'home', tiles: [] },
                  { id: pageId(next, [first]), name: next, icon: null, tiles: [] },
                ],
              });
              setSaid(t('admin.namedPages.turnedOn'));
            }}
          >
            {t('admin.namedPages.turnOn')}
          </Button>
        </div>
      </section>
    );
  }

  const pages = named.pages;
  const write = (next: NamedPage[], nav: Nav = named.nav) => onChange(next.length ? { nav, pages: next } : null);
  const patch = (index: number, change: Partial<NamedPage>) => write(pages.map((page, at) => (at === index ? { ...page, ...change } : page)));
  const claimedElsewhere = (key: string, index: number) => pages.some((page, at) => at !== index && page.tiles.includes(key));
  const isOn = (key: string, index: number) => pages[index]!.tiles.includes(key) || (index === 0 && !pages.some((page) => page.tiles.includes(key)));
  const move = (index: number, by: number) => {
    const to = index + by;
    if (to < 0 || to >= pages.length) return;
    const next = [...pages];
    const [page] = next.splice(index, 1);
    next.splice(to, 0, page!);
    write(next);
    setSaid(t('admin.namedPages.movedSaid', { name: isolate(page!.name), position: to + 1, count: pages.length }));
  };
  const remove = (index: number) => {
    const page = pages[index]!;
    const next = pages.filter((_, at) => at !== index);
    // One page left is no pages: the board as it was.
    write(next.length < 2 ? [] : next);
    setSaid(next.length < 2 ? t('admin.namedPages.turnedOff') : t('admin.namedPages.removedSaid', { name: isolate(page.name) }));
  };
  const toggle = (key: string, index: number, on: boolean) => {
    const page = pages[index]!;
    const own = on ? [...page.tiles.filter((k) => k !== key), key] : page.tiles.filter((k) => k !== key);
    // In the board's order, so the list reads as the screen does.
    const order = tiles.map((tile) => tile.key);
    const rank = (k: string) => { const at = order.indexOf(k); return at < 0 ? order.length : at; };
    patch(index, { tiles: own.sort((a, b) => rank(a) - rank(b)) });
  };
  const unnamed = pages.some((page) => !page.name.trim());

  return (
    <section className="grid gap-sm" aria-labelledby="named-pages-title">
      <div className="grid gap-2xs">
        <h3 id="named-pages-title" className="m-0 text-md font-semibold">{t('admin.namedPages.title')}</h3>
        <p className="m-0 text-sm text-ink-2">{t('admin.namedPages.hint')}</p>
      </div>
      <p className="sr-only" role="status" aria-live="polite">{said}</p>
      <Segmented<Nav>
        label={t('admin.namedPages.nav')}
        value={named.nav}
        options={[
          { value: 'tabs', label: t('admin.namedPages.nav.tabs') },
          { value: 'rail', label: t('admin.namedPages.nav.rail') },
        ]}
        onChange={(nav) => write(pages, nav)}
      />
      <p className="m-0 text-sm text-ink-2">{t('admin.namedPages.nav.note')}</p>
      {unnamed && <Note tone="alert">{t('admin.namedPages.noName')}</Note>}
      <ol className="m-0 grid list-none gap-sm p-0" aria-label={t('admin.namedPages.list')}>
        {pages.map((page, index) => {
          const shownName = page.name.trim() || t('admin.namedPages.page', { n: index + 1 });
          const onPage = tiles.filter((tile) => isOn(tile.key, index));
          return (
            <li key={page.id} className="grid gap-xs rounded-md border border-rule p-sm">
              <div className="flex flex-wrap items-center gap-xs">
                <Input
                  size="sm"
                  className="min-w-0 flex-1"
                  aria-label={t('admin.namedPages.name', { n: index + 1 })}
                  value={page.name}
                  maxLength={PAGE_NAME_MAX}
                  onChange={(event) => patch(index, { name: event.target.value })}
                />
                <Select
                  className="hda-input--sm w-auto"
                  aria-label={t('admin.namedPages.icon', { name: isolate(shownName) })}
                  value={page.icon ?? ''}
                  onChange={(event) => patch(index, { icon: (event.target.value || null) as NamedPageIcon | null })}
                >
                  <option value="">{t('admin.namedPages.icon.none')}</option>
                  {(PAGE_ICONS as NamedPageIcon[]).map((icon) => (
                    <option key={icon} value={icon}>{t(`admin.namedPages.icon.${icon}`)}</option>
                  ))}
                </Select>
                <Button size="tiny" variant="quiet" icon aria-label={t('admin.namedPages.up', { name: isolate(shownName) })} disabled={index === 0} onClick={() => move(index, -1)}>
                  <ArrowUp aria-hidden="true" size={16} />
                </Button>
                <Button size="tiny" variant="quiet" icon aria-label={t('admin.namedPages.down', { name: isolate(shownName) })} disabled={index === pages.length - 1} onClick={() => move(index, 1)}>
                  <ArrowDown aria-hidden="true" size={16} />
                </Button>
                <Button size="tiny" variant="quiet" icon aria-label={t('admin.namedPages.remove', { name: isolate(shownName) })} onClick={() => remove(index)}>
                  <Trash2 aria-hidden="true" size={16} />
                </Button>
              </div>
              {index === 0 && <p className="m-0 text-sm text-ink-2">{t('admin.namedPages.first')} {t('admin.namedPages.restHint')}</p>}
              <fieldset className="m-0 grid gap-2xs border-0 p-0">
                <legend className="mb-2xs text-sm font-medium">{t('admin.namedPages.tiles', { name: isolate(shownName) })}</legend>
                <div className="flex flex-wrap gap-x-sm gap-y-2xs">
                  {tiles.map((tile) => {
                    const on = isOn(tile.key, index);
                    // Home keeps a tile no other page has: it cannot be left on no page.
                    const locked = index === 0 && on && !claimedElsewhere(tile.key, index);
                    return (
                      <Check
                        key={tile.key}
                        label={tile.name}
                        checked={on}
                        disabled={locked}
                        onChange={(event) => toggle(tile.key, index, event.target.checked)}
                      />
                    );
                  })}
                </div>
                {!onPage.length && <p className="m-0 text-sm text-ink-2">{t('admin.namedPages.empty', { name: isolate(shownName) })}</p>}
              </fieldset>
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap items-center gap-xs">
        <Button
          size="sm"
          disabled={pages.length >= MAX_NAMED_PAGES}
          onClick={() => {
            const name = t('admin.namedPages.newName');
            write([...pages, { id: pageId(name, pages.map((page) => page.id)), name, icon: null, tiles: [] }]);
          }}
        >
          {t('admin.namedPages.add')}
        </Button>
        {pages.length >= MAX_NAMED_PAGES && <span className="text-sm text-ink-2">{t('admin.namedPages.full', { count: MAX_NAMED_PAGES })}</span>}
        <Button
          size="sm"
          variant="quiet"
          className="ms-auto"
          onClick={() => {
            onChange(null);
            setSaid(t('admin.namedPages.turnedOff'));
          }}
        >
          {t('admin.namedPages.turnOff')}
        </Button>
      </div>
    </section>
  );
}
