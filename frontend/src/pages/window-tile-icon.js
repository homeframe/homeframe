/**
 * A tile's own menu, opened by pressing and holding it (#307): Change icon.
 *
 * The icon is this screen's by default; "On every screen" makes it the
 * board's, for every screen that shows it (backend api/tile_icons.py,
 * models/tile_icons.py). Nothing here changes what the tile does. Offered on
 * a screen of its own that may change its settings (never a kid's or a
 * guest's: the server refuses those too), and code on demand (core/lazy.js):
 * window-tiles.js loads it on the first hold (window-extras.js).
 */

import { t } from '../core/i18n.js';
import '../core/ondemand-words.js';
import { sendJson } from '../runtime/api.js';
import { glyph } from './window-common.js';
import { chip, chips, row, rowName, rowOpen, rows, sheetNote, switchButton } from './window-parts.js';
import { usualIcon } from './window-tiles.js';

/** The icons a tile can wear: the server's (models/tile_icons.py `TileIcon`), less the ones that draw the same as another. */
export const TILE_ICONS = [
  'home', 'light', 'switch', 'power', 'flash', 'fan', 'temperature', 'fire',
  'snowflake', 'humidity', 'humidifier', 'waterPercent', 'cover', 'window', 'door', 'garage',
  'lock', 'shieldHome', 'camera', 'mediaPlayer', 'speaker', 'music', 'timer', 'food',
  'autorenew', 'vacuum', 'car', 'battery', 'sleep', 'person', 'calendar', 'weather', 'motion',
  'wifi', 'phone', 'airplane',
];

/** Put `icon` on the tile in place. */
function paintIcon(built, icon) {
  built.label.querySelector('svg')?.replaceWith(glyph(icon));
  built.tile = { ...built.tile, icon };
}

/**
 * Save one tile's icon: this screen's, or with `everywhere` the board's.
 * Resolves to the icons this screen draws on the board now.
 */
export async function saveTileIcon(panelId, board, key, icon, everywhere) {
  const said = await sendJson('PUT', `/api/panels/${encodeURIComponent(panelId)}/tile-icon`, { board, key, icon, everywhere });
  return said?.icons ?? {};
}

/** Open the held tile's menu. `built` is the tile as window-tiles.js built it,
 *  `key` its key, `tile` the board's own (before any changed icon). */
export function openTileMenu(w, built, key, tile = built.tile) {
  // Only a screen of its own (not a preview), and one that may change its
  // settings (not a kid's: hello's `access.settings`).
  if (!w.live?.panelId || w.live.mayChange?.() === false) return;
  const name = String(tile.label ?? '');
  const shown = () => built.tile.icon ?? usualIcon(tile);
  const menu = () => ({
    title: name || t('tileMenu.title'),
    icon: shown(),
    sections: [rows([row([rowOpen([glyph(shown()), rowName(t('tileMenu.changeIcon'))], () => openIcons())], ['hd-win__row--solo'])])],
    paint: () => {},
  });
  w.openBuilt(menu(), { route: 'tile' });

  function openIcons() {
    let everywhere = false;
    const everySwitch = switchButton(t('tileMenu.everywhere'), () => {
      everywhere = !everywhere;
      everySwitch.classList.toggle('is-on', everywhere);
      everySwitch.setAttribute('aria-pressed', String(everywhere));
    });
    everySwitch.setAttribute('aria-pressed', 'false');
    const pick = async (icon) => {
      try {
        const icons = await saveTileIcon(w.live.panelId, w.live.dashboard?.id, key, icon, everywhere);
        if (w.live.dashboard) w.live.dashboard.tile_icons = icons;
        paintIcon(built, icons[key] ?? usualIcon(tile));
        w.closeSheet();
      } catch (error) {
        w.showNote?.(error?.status === 403 ? t('access.ask_adult') : t('tileMenu.failed'), 'warning');
      }
    };
    const current = shown();
    const grid = chips(TILE_ICONS.map((icon) => {
      const node = chip('', () => pick(icon), { iconName: icon, label: t(`tileMenu.icon.${icon}`) });
      node.setAttribute('aria-pressed', String(icon === current));
      if (icon === current) node.classList.add('is-solid');
      return node;
    }), 'hd-win__icon-grid');
    w.openBuilt({
      title: t('tileMenu.changeIcon'),
      icon: current,
      sections: [
        grid,
        rows([row([rowName(t('tileMenu.everywhere')), everySwitch], ['hd-win__row--solo'])]),
        sheetNote(t('tileMenu.hint')),
        chips([chip(t('tileMenu.usual'), () => pick(null))]),
      ],
      paint: () => {},
    }, { back: () => w.openBuilt(menu(), { route: 'tile' }), route: 'tile-icon' });
  }
}
