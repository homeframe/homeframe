/**
 * App mode (docs/APP-MODE.md): the window on someone's own phone, as an app.
 *
 * The Homeframe app set up **As my personal app**, or a person signed in on
 * their phone, gets this instead of the phone page (window-phone.js): a
 * bottom tab bar, a large title that collapses as the page scrolls, pages
 * that drill down (Rooms → a room → a light), grouped list rows with
 * switches, bottom sheets with big sliders for brightness, heat and volume,
 * and a mini player above the tab bar on every tab. A room's screen (a
 * display, a wall, an old phone on a nightstand) never gets it.
 *
 * What is on it is the person's own layout (backend core/app_layout.py): up
 * to five tabs, what is on each and in what order, and favorites pinned to
 * the top. They change it here (Edit), with drag to reorder and plain
 * buttons for everything a drag does. The board still says what the house
 * has (its rooms, cameras, doors, speakers): the layout only says where.
 *
 * The page is the document, as the phone page's is (window.css
 * `:root.hd-phone`), so iOS keeps its momentum and status-bar tap. A page
 * pushed onto a tab is one level of Back (core/surface-manager.js), so the
 * phone's own back swipe and Android's Back go back a page, as in any app.
 * What only the app can do (a buzz under the finger, the share sheet, Face ID
 * for a PIN) goes through core/native.js and is skipped where there is no app.
 */

import { el, icon as iconEl, NAME, setText } from '../core/dom.js';
import { ICONS as SHARED } from '../core/icons.js';
import { getJson, postJson, sendJson } from '../runtime/api.js';

/* The app's own three glyphs, in the shared set's stroke language (core/icons.js):
 * here, not there, so a screen that is not an app never carries them. */
const ICONS = {
  ...SHARED,
  star: { d: 'M12 3.5l2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.8l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z', stroke: true },
  inbox: { d: 'M4 13.5 6.5 5h11l2.5 8.5V19H4zM4 13.5h4.5a3.5 3.5 0 0 0 7 0H20', stroke: true },
  minus: { d: 'M5 12h7M12 12h7', stroke: true },
};
import { friendlyName, isolate } from '../core/format.js';
import { featureOn } from '../core/features.js';
import { t } from '../core/i18n.js';
import { lockPageScroll, trackPageScroll } from '../core/scroll-lock.js';
import { getSurfaceManager } from '../core/surface-manager.js';
import { coverAt, getMusicMode, onMusicMode, roomsIn } from '../core/music-mode.js';
import { getMessages, onMessages } from '../core/messages.js';
import { prefersReducedMotion } from '../core/motion.js';
import { canOpenAppSettings } from '../core/app-bridge.js';
import { appWhere, capabilities, cornerOwner, haptic, knownCapabilities, onAppWhere, openQuickAdd, setQuickButton, share, timersChanged } from '../core/native.js';
import { onHaAway } from '../core/health.js';
import { timerLeft } from '../core/cook.js';
import * as houseTimers from '../core/house-timers.js';
import { countdownText, formatDuration } from './cook-time.js';
import { idsOf, snapshotFor } from './window-common.js';
import { optimistic, stateWords } from './window-parts.js';
import { locksSheet } from './window-sheets.js';
import { tileValue } from './window-tiles.js';
import { choreLine, choresIo } from './window-chores-io.js';
import { createMiniPlayer, miniSource } from './window-phone-player.js';
import { createMusicModeController } from './music-mode/controller.js';
import { openMusicMode } from './music-mode/open.js';
import { guestRoomFor, untilWords } from './window-guest-stay.js';
import { getGuestStay, onGuestStay } from '../core/guest-stay.js';
import { choresFor, eventLine, phoneCameras, phoneLayout, quickTiles, roomSummary, whoIsHome } from './window-phone.js';

/** Each tab kind's glyph and words. */
const TAB_LOOK = {
  home: ['home', 'app.tab.home'],
  rooms: ['floorPlan', 'app.tab.rooms'],
  music: ['music', 'app.tab.music'],
  cameras: ['camera', 'app.tab.cameras'],
  security: ['shieldHome', 'app.tab.security'],
  inbox: ['inbox', 'app.tab.inbox'],
  custom: ['star', 'app.tab.custom'],
};

/** Domains a row switches on and off with one tap. */
const SWITCHED = new Set(['light', 'switch', 'fan', 'input_boolean']);
/** A camera's still while its page is in view (the live picture is a tap away). */
const CAMERA_REFRESH_MS = 15_000;
/** Lights a room's page lists before "More in this room". */
const ROOM_LIGHTS_MAX = 12;
/** What is next in the queue, at most. */
const QUEUE_MAX = 15;
/** A pull this far down the top of a page refreshes it. */
const PULL_PX = 72;
/** Back in front after this long, where its person is (and who is home) is asked again. */
const WHERE_AFTER_MS = 5 * 60_000;
/** Timers named on the home tab; the Timers sheet has them all. */
const TIMERS_MAX = 4;
/** An edit is kept this long after the last change. */
const SAVE_MS = 700;

/** Words for a tab: its own title, else its kind's. */
export function tabTitle(tab) {
  return tab?.title || t(TAB_LOOK[tab?.kind]?.[1] ?? 'app.tab.custom');
}

/** The tab a layout opens on, by where its person is. */
export function firstTab(layout, context = 'home') {
  const ids = (layout?.tabs ?? []).map((tab) => tab.id);
  const wanted = layout?.first?.[context === 'away' ? 'away' : 'home'];
  return ids.includes(wanted) ? wanted : ids[0] ?? null;
}

/** A section moved within a list: a new array, `from` at `to` (clamped). */
export function moved(list, from, to) {
  const out = [...list];
  if (from < 0 || from >= out.length) return out;
  const [item] = out.splice(from, 1);
  out.splice(Math.max(0, Math.min(out.length, to)), 0, item);
  return out;
}

/** The entities a person may pin, from what the board has: lights, switches, fans, scenes, blinds, speakers. */
export function pinnable(config = {}, rooms = [], states = {}, kid = false) {
  const ids = new Set();
  for (const room of rooms) {
    for (const key of ['lights', 'fans', 'covers']) for (const id of room?.[key] ?? []) ids.add(id);
    for (const scene of room?.scenes ?? []) if (scene?.entity) ids.add(scene.entity);
    for (const media of room?.media ?? []) if (media?.entity) ids.add(media.entity);
  }
  for (const tile of config.tiles ?? []) for (const id of tile.entities ?? (tile.entity ? [tile.entity] : [])) ids.add(id);
  for (const id of idsOf(config.speakers) ?? []) ids.add(id);
  if (!kid) for (const id of idsOf(config.climate) ?? []) ids.add(id);
  const allowed = kid
    ? /^(light|switch|fan|cover|media_player|scene|input_boolean)\./
    : /^(light|switch|fan|cover|media_player|scene|script|input_boolean|climate)\./;
  return [...ids].filter((id) => allowed.test(id) && (!states || !Object.keys(states).length || states[id]));
}

/** Keep the person's edit (backend api/app_layout.py); the answer is the layout as kept. */
const saveLayout = (layout) => sendJson('PUT', '/api/app/layout', { layout });
/** Start their app again from a starting layout. */
const resetLayout = (template) => postJson('/api/app/layout/reset', { template });
/** A starting layout as a preview draws it (`?app=1&layout=kid`); null when unknown. */
export const templateLayout = (id) => getJson(`/api/app/templates/${encodeURIComponent(id)}`).catch(() => null);

/** The app part of a window face: `w` is the face's shared state (pages/window.js), `given` the layout's answer. */
export function installApp(w, doc = globalThis.document, given = {}) {
  const { config, root } = w;
  w.phone = true;
  const win = doc?.defaultView ?? globalThis;
  const { context } = phoneLayout(config);
  root.classList.add('hd-win--phone', 'hd-win--app', `hd-win--${context}`);
  const html = doc?.documentElement;
  html?.classList.add('hd-phone', 'hd-app');
  // The newest face holds the page's classes: a board drawn again (its language's words
  // arrived) is not in the page yet when the one before it lets go.
  if (html) html.__hdPhoneRoot = root;
  trackPageScroll(doc);

  let layout = given.layout;
  const info = { kid: Boolean(given.person?.kid), sections: given.sections ?? [], templates: given.templates ?? [], tabKinds: given.tab_kinds ?? Object.keys(TAB_LOOK), maxTabs: given.max_tabs ?? 5, preview: Boolean(given.preview) };
  // Home or away (#400): the phone's own app first, then what the server
  // answered (Home Assistant, or what this phone said last), then the board's.
  let where = (info.preview ? null : appWhere(win) ?? given.where) ?? context;
  // Who is home by their phones; this phone's own word is newer than the server's answer.
  const withMine = (list) => (list ?? []).map((p) => (p.me && appWhere(win) ? { ...p, where: appWhere(win) } : p));
  let house = withMine(given.house);
  let unsure = given.unsure === true;
  // They went somewhere themselves since the app came to the front: nothing moves under them.
  let settled = false;
  const timers = [];
  const cleanups = [];
  const controller = createMusicModeController({ api: w.live.api, notify: (text) => w.showNote?.(text, 'warning') });
  const reduced = () => prefersReducedMotion(win);

  /* --- the shell: the screen, the bar over it, the mini player, the tabs --- */
  const views = el('main', { class: 'hd-app__views' });
  const barTitle = el('span', { class: 'hd-app__bar-title', attrs: { ...NAME, 'aria-hidden': 'true' } });
  const backBtn = el('button', {
    class: 'hd-app__back',
    attrs: { type: 'button', 'data-control': '', 'data-nav-back': '', 'aria-label': t('app.back') },
    children: [iconEl(ICONS.chevronLeft, { size: 26 }), el('span', { class: 'hd-app__back-text' })],
    on: { click: () => pop() },
  });
  const editBtn = el('button', {
    class: 'hd-app__action',
    attrs: { type: 'button', 'data-control': '' },
    text: t('app.edit'),
    on: { click: () => openEditor() },
  });
  const moreBtn = el('button', {
    class: ['hd-app__action', 'is-icon'],
    attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.more') },
    children: [iconEl(ICONS.dotsVertical, { size: 24 })],
    on: { click: () => w.openHouse?.() },
  });
  // Quick add, where the app around the page has its own sheet (#411): the
  // app's floating + is hidden then, since the tab bar is in its corner.
  const quickBtn = el('button', {
    class: ['hd-app__action', 'is-icon'],
    attrs: { type: 'button', 'data-control': '', 'data-quick-add': '', 'aria-label': t('app.quickAdd') },
    children: [iconEl(ICONS.plus, { size: 24 })],
    on: { click: () => { haptic('light', win); openQuickAdd(win); } },
  });
  quickBtn.hidden = true;
  const bar = el('header', { class: 'hd-app__bar', children: [backBtn, barTitle, el('span', { class: 'hd-app__actions', children: [quickBtn, editBtn, moreBtn] })] });
  const tabBar = el('nav', { class: 'hd-app__tabs', attrs: { 'aria-label': t('app.tabs') } });
  const pull = el('div', { class: 'hd-app__pull', attrs: { 'aria-hidden': 'true' }, children: [iconEl(ICONS.autorenew, { size: 22 })] });
  const player = createMiniPlayer(w, { onOpen: () => openNowPlaying() });
  player.root.classList.add('hd-app__mini');
  const shell = el('div', { class: 'hd-app__shell', children: [bar, pull, views, player.root, tabBar] });
  root.replaceChildren(shell);
  // The screens scroll in their own box, between the bar and the mini player and
  // tabs: nothing scrolls under them, as in an app (and iOS keeps its momentum).
  const scrollY = () => views.scrollTop ?? 0;
  // A sheet of the window's own (a light, the doors, the house menu) is over the
  // whole app: what is under it is out of reach until it closes.
  // One on its way out (`is-closing`) covers nothing: the app is in reach as it goes.
  const COVERS = ':scope > .hd-win__overlay:not(.is-closing), :scope > .hd-app-sheet:not(.is-closing)';
  const coverWatch = typeof MutationObserver === 'function'
    ? new MutationObserver((changes) => {
      for (const change of changes) {
        for (const node of change.addedNodes ?? []) {
          if (node.nodeType === 1 && node.matches?.('.hd-win__overlay, .hd-app-sheet')) {
            coverWatch.observe(node, { attributes: true, attributeFilter: ['class'] });
          }
        }
      }
      shell.inert = Boolean(root.querySelector(COVERS));
    })
    : null;
  coverWatch?.observe(root, { childList: true });
  cleanups.push(() => coverWatch?.disconnect());

  /* --- the bottom corner (#411): the app's own + floats there, over the last tab ---
     An app that can hide it is asked to, and the bar offers quick add instead;
     an older one keeps its +, and the tab bar and mini player keep out of its
     way (`leaves-corner`). A browser has no + and nothing changes. The iPhone
     app says what it can do on its object, so this is settled before the first
     paint; the Android app answers hello within a moment. */
  let released = false;
  const bridged = canOpenAppSettings(win);
  const holdCorner = (caps) => {
    if (released) return;
    const owner = cornerOwner(caps, bridged);
    root.classList.toggle('leaves-corner', owner === 'app');
    quickBtn.hidden = owner !== 'page' || info.preview;
    if (owner === 'page') {
      setQuickButton(false, win);
      // Back to the phone page (or another board): the app's + is back too.
      cleanups.push(() => setQuickButton(true, win));
    }
  };
  capabilities(win).then(holdCorner, () => holdCorner(new Set()));

  /* --- the house's timers (#400): at the top of the home tab while any runs --- */
  if (!info.preview) {
    houseTimers.takeHouseTimers(given.timers, { fresh: false });
    cleanups.push(houseTimers.followCook(), houseTimers.onHouseTimers(() => timersChanged(win)));
    w.appTimersSheet = () => ({ house: houseTimers, note: knownCapabilities(win).has('timers') ? t('timers.phoneNote') : '' });
    cleanups.push(() => { delete w.appTimersSheet; });
  }
  /** Each running timer's row, with its countdown; nothing at all while there is none. */
  function timersGroup(screen) {
    const list = el('div', { class: 'hd-app__rows' });
    const node = el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('timers.title') }, children: [el('h2', { class: 'hd-app__group-title', text: t('timers.title') }), list] });
    let shown = [];
    const tick = () => {
      for (const { timer, subNode } of shown) {
        if (timer.state !== 'done') setText(subNode, countdownText(timerLeft(timer)));
      }
    };
    const draw = () => {
      shown = houseTimers.getHouseTimers().slice(0, TIMERS_MAX).map((timer) => {
        const what = timer.label || formatDuration(timer.seconds);
        const r = row({ glyph: 'timer', name: timer.recipe ? `${isolate(what)} · ${isolate(timer.recipe)}` : what, sub: t('timers.up'), open: () => w.openPath?.('timers') });
        r.node.classList.toggle('is-on', timer.state !== 'paused');
        return { timer, ...r };
      });
      node.hidden = !shown.length;
      list.replaceChildren(...shown.map((r) => r.node));
      tick();
    };
    draw();
    screen.ends.push(houseTimers.onHouseTimers(draw));
    const clock = setInterval(tick, 1000);
    screen.ends.push(() => clearInterval(clock));
    return node;
  }

  /* --- screens: one stack per tab; only the one in front is in the page --- */
  /** @type {Map<string, Array<object>>} */
  const stacks = new Map();
  let current = null;
  let pagesHandle = null;
  const top = () => stacks.get(current)?.at(-1) ?? null;
  const depth = () => (stacks.get(current)?.length ?? 1) - 1;

  function makeScreen({ title, large = true, build, key = null }) {
    const largeTitle = large ? el('h1', { class: 'hd-app__large', text: title, attrs: { ...NAME } }) : null;
    const body = el('div', { class: 'hd-app__body' });
    const node = el('section', { class: 'hd-app__screen', attrs: { 'aria-label': title }, children: [largeTitle, body].filter(Boolean) });
    const screen = { title, large, node, body, largeTitle, paints: [], ends: [], refresh: [], scroll: 0, key };
    build(screen);
    return screen;
  }
  const endScreen = (screen) => { for (const end of screen.ends) end(); screen.ends = []; };

  let titleWatch = null;
  function show(screen, how = null) {
    views.replaceChildren(screen.node);
    const atRoot = depth() === 0;
    backBtn.hidden = atRoot;
    const below = stacks.get(current)?.at(-2);
    setText(backBtn.querySelector('.hd-app__back-text'), below?.title ?? '');
    editBtn.hidden = !atRoot || info.preview;
    setText(barTitle, screen.title);
    bar.classList.toggle('has-large', Boolean(screen.largeTitle));
    bar.classList.toggle('is-compact', !screen.largeTitle);
    titleWatch?.disconnect();
    if (screen.largeTitle && typeof IntersectionObserver === 'function') {
      titleWatch = new IntersectionObserver(([entry]) => bar.classList.toggle('is-compact', !entry.isIntersecting), { root: views });
      titleWatch.observe(screen.largeTitle);
    }
    if (how && !reduced()) {
      screen.node.classList.remove('is-pushed', 'is-popped');
      void screen.node.offsetWidth;
      screen.node.classList.add(how);
    }
    for (const paint of screen.paints) paint(w.live.states ?? {});
    views.scrollTop = screen.scroll ?? 0;
    syncTabs();
  }

  function remember() {
    const screen = top();
    if (screen) screen.scroll = scrollY();
  }

  function push(spec) {
    settled = true;
    remember();
    const screen = makeScreen({ ...spec, large: false });
    stacks.get(current).push(screen);
    show(screen, 'is-pushed');
    pagesChanged();
    return screen;
  }

  function pop() {
    const stack = stacks.get(current);
    if (!stack || stack.length < 2) return false;
    endScreen(stack.pop());
    show(stack.at(-1), 'is-popped');
    pagesChanged();
    return true;
  }

  function replaceTop(spec, how) {
    const stack = stacks.get(current);
    endScreen(stack.pop());
    const screen = makeScreen({ ...spec, large: false });
    stack.push(screen);
    show(screen, how);
  }

  /* Each page pushed is one level of Back (the phone's back swipe, Android's Back, Escape). */
  function pagesChanged() {
    const levels = depth();
    if (levels > 0 && !pagesHandle) {
      pagesHandle = getSurfaceManager().request({ key: 'app-pages', layer: 'sheet', back: () => pop(), depth: () => depth() });
    } else if (levels === 0 && pagesHandle) {
      pagesHandle.end();
      pagesHandle = null;
    } else pagesHandle?.update();
  }

  function selectTab(id, { fromTap = false } = {}) {
    if (!layout.tabs.some((tab) => tab.id === id)) return;
    if (fromTap) settled = true;
    if (fromTap && id === current) {
      // The tab in front tapped again: back to its top, as an app does.
      const stack = stacks.get(current);
      while (stack.length > 1) endScreen(stack.pop());
      stack[0].scroll = 0;
      show(stack[0]);
      pagesChanged();
      return;
    }
    remember();
    current = id;
    if (!stacks.has(id)) stacks.set(id, [makeScreen(rootSpec(layout.tabs.find((tab) => tab.id === id)))]);
    show(top());
    pagesChanged();
    if (fromTap) haptic('light', win);
    if (layout.tabs.find((tab) => tab.id === id)?.kind === 'music') controller.refresh();
  }

  function syncTabs() {
    for (const button of tabBar.children) {
      const on = button.dataset.tab === current;
      button.classList.toggle('is-current', on);
      if (on) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
  }

  function buildTabs() {
    tabBar.replaceChildren(...layout.tabs.map((tab) => el('button', {
      class: 'hd-app__tab',
      attrs: { type: 'button', 'data-control': '', 'data-tab': tab.id },
      children: [iconEl(ICONS[TAB_LOOK[tab.kind]?.[0]] ?? ICONS.star, { size: 26 }), el('span', { text: tabTitle(tab), attrs: { ...NAME } })],
      on: { click: () => selectTab(tab.id, { fromTap: true }) },
    })));
    tabBar.hidden = layout.tabs.length < 2;
    root.classList.toggle('has-tabs', layout.tabs.length >= 2);
  }

  /** The layout changed (an edit, a reset): every tab built again, the same tab in front where it still is. */
  function relayout(next) {
    layout = next;
    for (const stack of stacks.values()) for (const screen of stack) endScreen(screen);
    stacks.clear();
    if (pagesHandle) { pagesHandle.end(); pagesHandle = null; }
    buildTabs();
    const keep = layout.tabs.some((tab) => tab.id === current) ? current : firstTab(layout, where);
    current = null;
    selectTab(keep);
  }

  /* --- grouped lists ----------------------------------------------------- */
  const group = (title, children, extra = null) => el('section', {
    class: ['hd-app__group', extra],
    attrs: title ? { 'aria-label': title } : {},
    children: [title ? el('h2', { class: 'hd-app__group-title', text: title }) : null, el('div', { class: 'hd-app__rows', children })].filter(Boolean),
  });

  /** A row: its glyph, its name and line, then what it ends with (a switch, a button, a chevron). */
  function row({ glyph = null, name = '', sub = '', open = null, end = [], chevron = Boolean(open), key = null }) {
    const nameNode = el('span', { class: 'hd-app__row-name', text: name, attrs: { ...NAME } });
    const subNode = el('span', { class: 'hd-app__row-sub', text: sub });
    const text = el('span', { class: 'hd-app__row-text', children: [nameNode, subNode] });
    const icon = glyph ? el('span', { class: 'hd-app__row-icon', attrs: { 'aria-hidden': 'true' }, children: [iconEl(ICONS[glyph] ?? ICONS.sensor, { size: 22 })] }) : null;
    const main = open
      ? el('button', { class: 'hd-app__row-main', attrs: { type: 'button', 'data-control': '' }, children: [icon, text, chevron ? el('span', { class: 'hd-app__chev', attrs: { 'aria-hidden': 'true' }, children: [iconEl(ICONS.chevronRight, { size: 20 })] }) : null].filter(Boolean), on: { click: open } })
      : el('div', { class: 'hd-app__row-main', children: [icon, text].filter(Boolean) });
    const node = el('div', { class: 'hd-app__row', children: [main, ...end.filter(Boolean)] });
    if (key) node.dataset.key = key;
    return { node, nameNode, subNode, icon, main };
  }

  /** An iOS-style switch: role=switch, flips under the finger and settles on the house's answer. */
  function toggle(label, onFlip) {
    const node = el('button', {
      class: 'hd-app__switch',
      attrs: { type: 'button', role: 'switch', 'aria-checked': 'false', 'aria-label': label, 'data-control': '' },
      children: [el('span', { class: 'hd-app__knob' })],
      on: { click: () => { haptic('light', win); onFlip(); } },
    });
    return node;
  }
  const setSwitch = (node, on) => {
    node.classList.toggle('is-on', on);
    node.setAttribute('aria-checked', String(on));
  };

  const button = (text, onClick, extra = null, label = null) => el('button', {
    class: ['hd-app__btn', extra],
    attrs: { type: 'button', 'data-control': '', ...(label ? { 'aria-label': label } : {}) },
    text,
    on: { click: onClick },
  });

  const pagerBtn = (glyph, text, onClick) => el('button', {
    class: ['hd-app__btn', 'is-quiet', glyph === 'chevronRight' ? 'is-next' : null],
    attrs: { type: 'button', 'data-control': '' },
    children: [iconEl(ICONS[glyph], { size: 20 }), el('span', { text, attrs: { ...NAME } })],
    on: { click: onClick },
  });
  const call = (domain, service, data = {}) => w.live.callService?.(domain, service, data);
  const nameOf = (id) => friendlyName(w.live.states?.[id], {}, id);
  const isOn = (st) => ['on', 'open', 'opening', 'playing', 'heat', 'cool', 'auto', 'heat_cool'].includes(st?.state);

  /** One entity as a row, by what it is: a switch for a light, Run for a scene, a sheet for the rest. */
  function entityRow(id, screen, { name = null, glyph = null } = {}) {
    const domain = String(id).split('.')[0];
    const hold = optimistic();
    let sw = null;
    const end = [];
    if (SWITCHED.has(domain)) {
      sw = toggle(t('app.switchOf', { name: name ?? nameOf(id) }), () => {
        const to = !hold.shown(isOn(w.live.states?.[id]));
        hold.press(to);
        paint(w.live.states);
        call(domain === 'input_boolean' ? 'input_boolean' : domain, to ? 'turn_on' : 'turn_off', { target: { entity_id: id } });
      });
      end.push(sw);
    } else if (domain === 'scene' || domain === 'script') {
      end.push(button(t('app.run'), () => {
        haptic('success', win);
        call(domain, 'turn_on', { target: { entity_id: id } });
        w.showNote?.(t('app.ran', { name: isolate(name ?? nameOf(id)) }), 'info');
      }));
    } else if (domain === 'cover') {
      end.push(button('', () => {
        const st = w.live.states?.[id];
        call('cover', isOn(st) ? 'close_cover' : 'open_cover', { target: { entity_id: id } });
        haptic('light', win);
      }, 'is-cover'));
    }
    const open = domain === 'light' ? () => lightSheet(id)
      : domain === 'climate' ? () => climateSheet(id)
      : domain === 'media_player' ? () => volumeSheet(id)
      : (domain === 'scene' || domain === 'script') ? null
      : () => w.openEntity?.(id);
    const glyphOf = glyph ?? ({ light: 'light', switch: 'switch', fan: 'fan', cover: 'cover', media_player: 'speaker', scene: 'scene', script: 'script', climate: 'climate', input_boolean: 'switch' })[domain] ?? 'sensor';
    const r = row({ glyph: glyphOf, name: name ?? '', open, end, chevron: false, key: id });
    function paint(states) {
      const st = states?.[id];
      setText(r.nameNode, name ?? friendlyName(st, {}, id));
      let sub = stateWords(st);
      if (domain === 'light' && st?.state === 'on' && Number.isFinite(Number(st.attributes?.brightness))) {
        sub = t('app.percent', { value: Math.round((Number(st.attributes.brightness) / 255) * 100) });
      }
      if (domain === 'media_player') sub = st?.attributes?.media_title ? `${isolate(st.attributes.media_title)}` : stateWords(st);
      if (domain === 'climate') sub = climateLine(st);
      if (domain === 'scene' || domain === 'script') sub = '';
      setText(r.subNode, sub);
      const on = sw ? hold.shown(isOn(st)) : isOn(st);
      if (sw) setSwitch(sw, on);
      r.node.classList.toggle('is-on', on);
      if (domain === 'cover') setText(end[0], isOn(st) ? t('app.close') : t('app.open'));
    }
    screen.paints.push(paint);
    return r.node;
  }

  /** A room's "Guest staying" switch (#410): its end on the line under it; the
   *  room's page (Everything in this room) moves the end. */
  function guestRow(roomId, room, screen) {
    const stay = () => getGuestStay().find((r) => r.id === roomId);
    const sw = toggle(t('guestStay.title'), () => {
      const on = !stay()?.on;
      setSwitch(sw, on);
      sendJson('PUT', `/api/guest-stay/${encodeURIComponent(roomId)}`, { on }).catch((error) => {
        w.showNote?.(error?.detail?.error ?? t('guestStay.failed'), 'warning');
        paint();
      });
    });
    const r = row({ glyph: 'sleep', name: t('guestStay.title'), open: () => w.openRoom?.(room, null), end: [sw], chevron: false, key: `guest-stay:${roomId}` });
    function paint() {
      const now = stay();
      setSwitch(sw, Boolean(now?.on));
      setText(r.subNode, now?.on ? untilWords(now.until) : t('guestStay.off'));
    }
    screen.paints.push(paint);
    let shown = false;
    const off = onGuestStay(() => {
      if (r.node.isConnected) { shown = true; paint(); } else if (shown) off();
    });
    paint();
    return r.node;
  }

  function climateLine(st) {
    if (!st || st.state === 'unavailable') return t('phone.climate.notAnswering');
    const a = st.attributes ?? {};
    const target = Number(a.temperature);
    const now = Number(a.current_temperature);
    return [stateWords(st), Number.isFinite(target) ? t('app.setTo', { temp: Math.round(target) }) : '',
      Number.isFinite(now) ? t('window.climate.nowSmall', { temp: Math.round(now) }) : ''].filter(Boolean).join(' · ');
  }

  /* --- bottom sheets ------------------------------------------------------ */
  let sheetOpen = null;
  /** A sheet from the foot of the glass: a grabber to pull it down, Done, and what `build` puts in it. */
  function openSheet({ title, build }) {
    sheetOpen?.close(true);
    const paints = [];
    const body = el('div', { class: 'hd-app-sheet__body' });
    const grab = el('div', { class: 'hd-app-sheet__grab', attrs: { 'aria-hidden': 'true' } });
    const done = el('button', { class: 'hd-app-sheet__done', attrs: { type: 'button', 'data-control': '', 'data-nav-close': '' }, text: t('app.done'), on: { click: () => close() } });
    const head = el('div', { class: 'hd-app-sheet__head', children: [el('h2', { class: 'hd-app-sheet__title', text: title, attrs: { ...NAME } }), done] });
    const panel = el('div', { class: 'hd-app-sheet__panel', attrs: { role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, children: [grab, head, body] });
    const layer = el('div', { class: 'hd-app-sheet', children: [panel], on: { click: (event) => { if (event.target === layer) close(); } } });
    const ends = [];
    build(body, paints, ends);
    root.append(layer);
    const release = lockPageScroll(doc);
    let handle = null;
    let closed = false;
    function close(now = false) {
      if (closed) return;
      closed = true;
      release();
      for (const end of ends) end();
      handle?.end();
      if (sheetOpen === api) sheetOpen = null;
      if (now || reduced()) { layer.remove(); return; }
      layer.classList.add('is-closing');
      setTimeout(() => layer.remove(), 220);
    }
    const api = { close, paints, layer };
    sheetOpen = api;
    handle = getSurfaceManager().request({ key: 'app-sheet', layer: 'page', back: () => { close(); return true; } });
    // Pulled down by its grabber or its title line, as a phone's sheet is.
    let from = null;
    let moved = 0;
    const onDown = (event) => { from = event.clientY; moved = 0; panel.style.transition = 'none'; head.setPointerCapture?.(event.pointerId); };
    const onMove = (event) => {
      if (from === null) return;
      moved = Math.max(0, event.clientY - from);
      panel.style.transform = moved ? `translateY(${moved}px)` : '';
    };
    const onUp = () => {
      if (from === null) return;
      from = null;
      panel.style.transition = '';
      if (moved > 90) close();
      else panel.style.transform = '';
    };
    for (const part of [grab, head]) {
      part.addEventListener('pointerdown', onDown);
      part.addEventListener('pointermove', onMove);
      part.addEventListener('pointerup', onUp);
      part.addEventListener('pointercancel', onUp);
    }
    for (const paint of paints) paint(w.live.states ?? {});
    (body.querySelector('input, button') ?? done).focus?.({ preventScroll: true });
    return api;
  }

  /** A big slider in a sheet: its words, its value as it moves, and `commit` when the finger lifts. */
  function bigSlider({ label, value, min = 0, max = 100, step = 1, unit = '%', commit }) {
    const readout = el('span', { class: 'hd-app-slider__value' });
    const input = el('input', {
      class: 'hd-app-slider',
      attrs: { type: 'range', min: String(min), max: String(max), step: String(step), 'aria-label': label },
    });
    const say = (v) => {
      setText(readout, `${Math.round(v)}${unit}`);
      input.style.setProperty('--hd-app-fill', `${((v - min) / Math.max(1, max - min)) * 100}%`);
    };
    let dragging = false;
    input.addEventListener('input', () => { dragging = true; say(Number(input.value)); });
    input.addEventListener('change', () => { dragging = false; haptic('light', win); commit(Number(input.value)); });
    const node = el('div', { class: 'hd-app-slider__wrap', children: [el('div', { class: 'hd-app-slider__head', children: [el('span', { text: label }), readout] }), input] });
    const set = (v) => {
      if (dragging || !Number.isFinite(v)) return;
      input.value = String(v);
      say(v);
    };
    set(value);
    return { node, set };
  }

  function lightSheet(id) {
    openSheet({
      title: nameOf(id),
      build(body, paints) {
        const hold = optimistic();
        const sw = toggle(t('app.switchOf', { name: nameOf(id) }), () => {
          const to = !hold.shown(isOn(w.live.states?.[id]));
          hold.press(to);
          setSwitch(sw, to);
          call('light', to ? 'turn_on' : 'turn_off', { target: { entity_id: id } });
        });
        const level = bigSlider({ label: t('window.sheet.brightness'), value: 0, min: 1, commit: (v) => call('light', 'turn_on', { target: { entity_id: id }, brightness_pct: v }) });
        const more = row({ glyph: 'tune', name: t('app.moreControls'), open: () => { sheetOpen?.close(true); w.openEntity?.(id); } });
        body.append(group('', [row({ glyph: 'light', name: t('app.power'), end: [sw] }).node]), level.node, group('', [more.node]));
        paints.push((states) => {
          const st = states?.[id];
          setSwitch(sw, hold.shown(isOn(st)));
          const b = Number(st?.attributes?.brightness);
          level.set(st?.state === 'on' && Number.isFinite(b) ? Math.round((b / 255) * 100) : 0);
          const dims = !(st?.attributes?.supported_color_modes ?? []).every((m) => m === 'onoff');
          level.node.hidden = !dims;
        });
      },
    });
  }

  /** The heating schedule's pieces in the app's look (detail/heating.js `kit`, #398). */
  const scheduleKit = {
    section: (title, children) => group(title, children),
    choice: (label, options, current, onPick) => el('div', {
      class: 'hd-app__chips',
      attrs: { role: 'group', 'aria-label': label },
      children: options.map(([value, words]) => el('button', {
        class: 'hd-app__chip',
        attrs: { type: 'button', 'data-control': '', 'aria-pressed': String(value === current) },
        text: words,
        on: { click: () => { haptic('light', win); onPick(value); } },
      })),
    }),
    step: (glyph, label, onPress) => button(glyph, () => { haptic('light', win); onPress(); }, 'is-quiet', label),
    action: (words, onPress, primary = false, label = null) => button(words, onPress, primary ? null : 'is-quiet', label),
  };

  function climateSheet(id) {
    openSheet({
      title: nameOf(id),
      build(body, paints) {
        const big = el('span', { class: 'hd-app-temp__value' });
        const line = el('span', { class: 'hd-app-temp__line' });
        let target = null;
        const step = (by) => {
          const st = w.live.states?.[id];
          const a = st?.attributes ?? {};
          const s = Number(a.target_temp_step) || (String(a.temperature_unit ?? '').includes('C') ? 0.5 : 1);
          const base = Number.isFinite(target) ? target : Number(a.temperature);
          if (!Number.isFinite(base)) return;
          target = Math.max(Number(a.min_temp) || -100, Math.min(Number(a.max_temp) || 200, base + by * s));
          setText(big, `${Math.round(target * 10) / 10}°`);
          haptic('light', win);
          clearTimeout(timer);
          timer = setTimeout(() => call('climate', 'set_temperature', { target: { entity_id: id }, temperature: target }), 600);
        };
        let timer = null;
        const down = el('button', { class: 'hd-app-temp__step', attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.cooler') }, children: [iconEl(ICONS.minus, { size: 30 })], on: { click: () => step(-1) } });
        const up = el('button', { class: 'hd-app-temp__step', attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.warmer') }, children: [iconEl(ICONS.plus, { size: 30 })], on: { click: () => step(1) } });
        const modes = el('div', { class: 'hd-app__chips', attrs: { role: 'group', 'aria-label': t('app.mode') } });
        // The weekly schedule (#398), in a house that turned it on: its code then, not at start.
        const schedule = el('div', { class: 'hd-app__schedule' });
        if (featureOn('heating_schedule')) {
          import('../detail/heating.js')
            .then((module) => module.mountHeatingSchedule(schedule, id, { kit: scheduleKit }))
            .catch(() => {});
        }
        body.append(el('div', { class: 'hd-app-temp', children: [down, el('div', { class: 'hd-app-temp__mid', children: [big, line] }), up] }), modes, schedule,
          group('', [row({ glyph: 'tune', name: t('app.moreControls'), open: () => { sheetOpen?.close(true); w.openEntity?.(id); } }).node]));
        paints.push((states) => {
          const st = states?.[id];
          const a = st?.attributes ?? {};
          if (!timer) target = Number(a.temperature);
          setText(big, Number.isFinite(target) ? `${Math.round(target * 10) / 10}°` : '—');
          setText(line, climateLine(st));
          const list = (a.hvac_modes ?? []).slice(0, 5);
          if (modes.childElementCount !== list.length) {
            modes.replaceChildren(...list.map((mode) => el('button', {
              class: 'hd-app__chip', attrs: { type: 'button', 'data-control': '', 'data-mode': mode },
              text: stateWords({ state: mode }),
              on: { click: () => { haptic('light', win); call('climate', 'set_hvac_mode', { target: { entity_id: id }, hvac_mode: mode }); } },
            })));
          }
          for (const chip of modes.children) chip.setAttribute('aria-pressed', String(chip.dataset.mode === st?.state));
        });
      },
    });
  }

  /** Volume: a speaker's own, or with music mode on, the whole session's and each room's. */
  function volumeSheet(id = null) {
    const session = getMusicMode();
    const inSession = session?.active && (!id || roomsIn(session).some((r) => r.player_id === id || r.entity === id));
    openSheet({
      title: inSession ? t('app.volume') : nameOf(id),
      build(body, paints, ends) {
        if (inSession) {
          const all = bigSlider({ label: t('app.everywhere'), value: session.volume, commit: (v) => controller.setVolume(v) });
          body.append(all.node);
          const rooms = roomsIn(session).map((room) => {
            const s = bigSlider({ label: room.name, value: room.volume, commit: (v) => controller.setVolume(v, room.id) });
            body.append(s.node);
            return [room.id, s];
          });
          ends.push(onMusicMode(() => {
            const now = getMusicMode();
            all.set(now.volume);
            for (const [rid, s] of rooms) s.set(now.rooms.find((r) => r.id === rid)?.volume);
          }));
          return;
        }
        const level = bigSlider({ label: t('app.volume'), value: 0, commit: (v) => call('media_player', 'volume_set', { target: { entity_id: id }, volume_level: v / 100 }) });
        body.append(level.node, group('', [row({ glyph: 'tune', name: t('app.moreControls'), open: () => { sheetOpen?.close(true); w.openEntity?.(id); } }).node]));
        paints.push((states) => level.set(Math.round(Number(states?.[id]?.attributes?.volume_level ?? 0) * 100)));
      },
    });
  }

  /* --- sections ----------------------------------------------------------- */
  const rooms = () => w.houseRooms?.() ?? config.rooms ?? [];

  let briefAsked = null;
  /** The person's brief, read once for Today and Chores together (and again on a pull). */
  const briefOnce = (fresh = false) => {
    if (fresh || !briefAsked) briefAsked = Promise.resolve(w.live.api?.brief?.()).catch(() => null);
    return briefAsked;
  };

  const SECTION = {
    status(screen) {
      const who = el('p', { class: 'hd-app__who' });
      const quiet = w.quietNode ? el('div', { class: 'hd-app__quiet', children: [w.quietNode] }) : null;
      screen.paints.push((states) => {
        const people = [
          ...(idsOf(config.people) ?? []).map((id) => ({ id, state: states?.[id]?.state })),
          // Those whose own phone says it (#400), where Home Assistant doesn't.
          ...house.map((p) => ({ name: p.name, state: p.where === 'home' ? 'home' : 'not_home' })),
        ];
        // Somebody isn't known to be home or away: who is out, never "Nobody's home".
        const guess = unsure && !people.some((p) => p.state === 'home');
        setText(who, guess ? house.map((p) => t('phone.out', { name: isolate(p.name) })).join(' · ') : whoIsHome(people, (p) => p.name ?? w.personName?.(p.id, states?.[p.id]) ?? p.id));
      });
      return el('section', { class: 'hd-app__status', children: [quiet, who].filter(Boolean) });
    },

    favorites(screen) {
      const ids = layout.favorites ?? [];
      if (!ids.length) {
        return group(t('app.section.favorites'), [row({ glyph: 'star', name: t('app.favorites.none'), sub: t('app.favorites.how'), open: info.preview ? null : () => openFavorites() }).node]);
      }
      return group(t('app.section.favorites'), ids.map((id) => entityRow(id, screen)), 'is-favorites');
    },

    rooms(screen) {
      const list = rooms().filter((r) => r.lights?.length || r.covers?.length || r.scenes?.length || r.media?.length);
      if (!list.length) return null;
      return group(t('app.section.rooms'), list.map((room, at) => {
        const hold = optimistic();
        const lightsOn = (states) => (room.lights ?? []).some((id) => states?.[id]?.state === 'on');
        const sw = room.lights?.length ? toggle(t('app.lightsIn', { room: isolate(room.label ?? '') }), () => {
          const to = !hold.shown(lightsOn(w.live.states));
          hold.press(to);
          setSwitch(sw, to);
          call('light', to ? 'turn_on' : 'turn_off', { target: { entity_id: room.lights } });
        }) : null;
        const r = row({ glyph: 'home', name: room.label ?? '', open: () => openRoom(at, list), end: [sw], chevron: true });
        screen.paints.push((states) => {
          const s = roomSummary(room, states);
          setText(r.subNode, s.text);
          const on = hold.shown(lightsOn(states));
          if (sw) setSwitch(sw, on);
          r.node.classList.toggle('is-on', on);
        });
        return r.node;
      }));
    },

    lights(screen) {
      const ids = [...new Set(rooms().flatMap((r) => r.lights ?? []))];
      if (!ids.length) return null;
      const off = button(t('app.allOff'), () => {
        const on = ids.filter((id) => w.live.states?.[id]?.state === 'on');
        if (!on.length) return;
        haptic('success', win);
        call('light', 'turn_off', { target: { entity_id: on } });
      });
      const r = row({ glyph: 'light', name: '', open: () => push({ title: t('app.section.lights'), build: (s) => {
        s.body.append(group('', ids.map((id) => entityRow(id, s))));
      } }), end: [off] });
      screen.paints.push((states) => {
        const on = ids.filter((id) => states?.[id]?.state === 'on');
        setText(r.nameNode, on.length ? t('app.lightsOn', { count: on.length }) : t('app.lightsAllOff'));
        setText(r.subNode, on.slice(0, 3).map((id) => isolate(friendlyName(states[id], {}, id))).join(', '));
        off.hidden = !on.length;
      });
      return group(t('app.section.lights'), [r.node]);
    },

    climate(screen) {
      const ids = w.houseClimate?.() ?? idsOf(config.climate) ?? [];
      if (!ids.length) return null;
      return group(t('app.section.climate'), ids.map((id) => entityRow(id, screen)));
    },

    security(screen) {
      const ids = idsOf(config.locks) ?? [];
      if (!ids.length) return null;
      // The Doors sheet's own rows: Lock is one tap, Unlock and the garage ask again, a PIN where one is set.
      const built = locksSheet(w.live, ids, idsOf(config.locks?.lockouts) ?? [], { readOnly: config.locks?.read_only === true, ask: config.locks?.ask });
      screen.paints.push((states) => built.paint(states));
      return el('section', { class: ['hd-app__group', 'hd-app__security'], attrs: { 'aria-label': t('app.section.security') },
        children: [el('h2', { class: 'hd-app__group-title', text: t('app.section.security') }), el('div', { class: 'hd-app__rows is-doors', children: built.sections })] });
    },

    cameras(screen) {
      const list = phoneCameras(config);
      if (!list.length || !w.live.frigate) return null;
      const cams = list.map((c) => {
        const img = el('img', { attrs: { alt: '', width: '16', height: '9', decoding: 'async' } });
        const node = el('button', {
          class: 'hd-app__cam',
          attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.cameraLive', { name: isolate(c.label ?? c.camera) }) },
          children: [img, el('span', { class: 'hd-app__cam-label', text: c.label ?? c.camera, attrs: { ...NAME } })],
          on: { click: () => w.openCamera?.(c.camera) },
        });
        return { camera: c.camera, img, node, url: null };
      });
      const refresh = () => {
        if (doc?.hidden || !cams[0].node.isConnected) return;
        const tick = Math.floor(Date.now() / CAMERA_REFRESH_MS);
        for (const cam of cams) {
          const url = snapshotFor(w.live.frigate, cam.camera, tick);
          if (!url || url === cam.url) continue;
          cam.url = url;
          const next = new Image();
          next.onload = () => { if (cam.url === url) cam.img.src = url; cam.node.classList.add('is-ready'); };
          next.src = url;
        }
      };
      screen.paints.push(() => refresh());
      const timer = setInterval(refresh, CAMERA_REFRESH_MS);
      screen.ends.push(() => clearInterval(timer));
      return el('section', { class: ['hd-app__group', 'hd-app__cams'], attrs: { 'aria-label': t('app.section.cameras') }, children: cams.map((c) => c.node) });
    },

    nowplaying(screen) {
      const art = el('div', { class: 'hd-app-np__art', attrs: { 'aria-hidden': 'true' }, children: [iconEl(ICONS.music, { size: 48 })] });
      const title = el('h2', { class: 'hd-app-np__title', attrs: { ...NAME } });
      const artist = el('p', { class: 'hd-app-np__artist' });
      const where = el('p', { class: 'hd-app-np__where' });
      let source = null;
      const act = (session, speaker) => () => {
        haptic('light', win);
        if (source?.kind === 'session') session();
        else if (source?.entity) call('media_player', speaker, { target: { entity_id: source.entity } });
      };
      const ctrl = (glyph, label, onClick, big = false) => el('button', {
        class: ['hd-app-np__ctrl', big ? 'is-big' : null], attrs: { type: 'button', 'data-control': '', 'aria-label': label },
        children: [iconEl(ICONS[glyph], { size: big ? 40 : 30 })], on: { click: onClick },
      });
      const playBtn = ctrl('pause', t('app.pause'), act(() => controller.toggle(), 'media_play_pause'), true);
      const controls = el('div', { class: 'hd-app-np__controls', children: [
        ctrl('previous', t('app.previous'), act(() => controller.previous(), 'media_previous_track')),
        playBtn,
        ctrl('next', t('app.next'), act(() => controller.next(), 'media_next_track')),
      ] });
      const extra = el('div', { class: 'hd-app-np__extra', children: [
        button(t('app.volume'), () => volumeSheet(source?.kind === 'session' ? null : source?.entity)),
        button(t('app.musicMode'), () => openMusicMode(w.live, { preferRooms: source?.rooms ?? [] })),
        button(t('app.share'), () => share({ title: title.textContent, text: [title.textContent, artist.textContent].filter(Boolean).join(' · ') }, win), 'is-share'),
      ] });
      const empty = el('p', { class: 'hd-app__empty', text: t('app.nothingPlaying') });
      const card = el('section', { class: 'hd-app-np', attrs: { 'aria-label': t('app.section.nowplaying') }, children: [art, title, artist, where, controls, extra, empty] });
      let lastArt = null;
      const paint = (states) => {
        source = miniSource(getMusicMode(), states, { speakers: w.speakers?.() ?? [] });
        const has = Boolean(source && source.kind !== 'wall');
        card.classList.toggle('is-empty', !has);
        if (!has) return;
        setText(title, source.title);
        setText(artist, source.artist);
        setText(where, source.where);
        const image = source.image ? coverAt(source.image, 600) ?? source.image : null;
        if (image !== lastArt) {
          lastArt = image;
          art.style.backgroundImage = image ? `url("${image}")` : '';
          art.classList.toggle('has-art', Boolean(image));
        }
        playBtn.replaceChildren(iconEl(ICONS[source.playing ? 'pause' : 'play'], { size: 40 }));
        playBtn.setAttribute('aria-label', source.playing ? t('app.pause') : t('app.play'));
        extra.querySelector('.is-share').hidden = !knownShare();
      };
      screen.paints.push(paint);
      screen.ends.push(onMusicMode(() => paint(w.live.states)));
      return card;
    },

    speakers(screen) {
      const list = el('div', { class: 'hd-app__rows' });
      const node = el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('app.section.speakers') }, children: [el('h2', { class: 'hd-app__group-title', text: t('app.section.speakers') }), list] });
      let key = '';
      const paint = (states) => {
        const session = getMusicMode();
        const sessionRooms = (session?.rooms ?? []).filter((r) => r.available);
        if (sessionRooms.length) {
          const now = JSON.stringify(sessionRooms.map((r) => [r.id, r.in, r.playing, r.name]));
          if (now === key) return;
          key = now;
          list.replaceChildren(...sessionRooms.map((room) => {
            const sw = toggle(t('app.playIn', { room: isolate(room.name) }), () => {
              setSwitch(sw, !room.in);
              if (getMusicMode().active) controller.setRoom(room.id, !room.in);
              else controller.start([room.id]);
            });
            setSwitch(sw, room.in);
            return row({ glyph: 'speaker', name: room.name, sub: room.in ? t('app.inMusicMode') : room.playing ? t('app.playingHere') : t('app.idle'), end: [sw] }).node;
          }));
          return;
        }
        const ids = w.speakers?.() ?? [];
        const now = JSON.stringify(ids.map((id) => [id, states?.[id]?.state, states?.[id]?.attributes?.media_title]));
        if (now === key) return;
        key = now;
        list.replaceChildren(...ids.map((id) => {
          const st = states?.[id];
          return row({ glyph: 'speaker', name: friendlyName(st, {}, id), sub: st?.attributes?.media_title ? isolate(st.attributes.media_title) : stateWords(st), open: () => volumeSheet(id) }).node;
        }));
      };
      screen.paints.push(paint);
      screen.ends.push(onMusicMode(() => paint(w.live.states)));
      return node;
    },

    queue(screen) {
      const list = el('div', { class: 'hd-app__rows' });
      const node = el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('app.section.queue') }, children: [el('h2', { class: 'hd-app__group-title', text: t('app.section.queue') }), list] });
      let key = '';
      const paint = () => {
        const session = getMusicMode();
        const items = session?.active ? (session.queue?.items ?? []).slice(Math.max(0, (session.queue?.index ?? -1) + 1)).slice(0, QUEUE_MAX) : [];
        const now = JSON.stringify(items.map((i) => i.id));
        if (now === key) return;
        key = now;
        node.hidden = !items.length;
        list.replaceChildren(...items.map((item) => row({ glyph: 'audioTrack', name: item.title ?? item.name ?? '', sub: item.artist ?? '', open: () => { haptic('light', win); controller.playIndex(item.id); }, chevron: false }).node));
      };
      screen.paints.push(paint);
      screen.ends.push(onMusicMode(paint));
      return node;
    },

    browse() {
      const speaker = () => w.roomSpeaker?.() ?? w.speakers?.()[0];
      return group(t('app.section.browse'), [
        w.speakers?.().length ? row({ glyph: 'search', name: t('app.searchMusic'), open: () => w.openFindMusic?.(speaker()) }).node : null,
        row({ glyph: 'music', name: t('app.musicMode'), sub: t('app.musicModeHint'), open: () => openMusicMode(w.live, {}) }).node,
      ].filter(Boolean));
    },

    quick(screen) {
      const tiles = quickTiles(config).slice(0, 8);
      if (!tiles.length) return null;
      return group(t('app.section.quick'), tiles.map((tile) => {
        const r = row({ glyph: ({ light: 'light', media: 'speaker', cover: 'cover', timer: 'timer', fan: 'fan' })[tile.kind] ?? 'tune', name: tile.label ?? '', open: () => { haptic('light', win); w.activate?.(tile); }, chevron: false });
        screen.paints.push((states) => {
          const v = tileValue(tile, states, { frigate: w.live.frigate, speakers: w.speakers?.() ?? [], pets: w.pets, energy: w.energy, energyNow: w.energyNow });
          setText(r.subNode, `${v.value ?? ''}${v.unit ?? ''}`);
          r.node.classList.toggle('is-on', Boolean(v.on));
        });
        return r.node;
      }));
    },

    today(screen) {
      const list = el('div', { class: 'hd-app__rows' });
      const node = el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('phone.today.title') }, children: [el('h2', { class: 'hd-app__group-title', text: t('phone.today.title') }), list] });
      node.hidden = true;
      const read = async () => {
        const brief = await briefOnce();
        const events = brief?.person ? (brief.events ?? []).slice(0, 5) : [];
        node.hidden = !events.length;
        list.replaceChildren(...events.map((e) => row({ glyph: 'calendar', name: e.title ?? '', sub: eventLine(e), open: () => w.openPath?.('calendar') }).node));
      };
      screen.refresh.push(read);
      read();
      return node;
    },

    chores(screen) {
      const list = el('div', { class: 'hd-app__rows' });
      const node = el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('phone.chores.title') }, children: [el('h2', { class: 'hd-app__group-title', text: t('phone.chores.title') }), list] });
      node.hidden = true;
      const read = async () => {
        const brief = await briefOnce();
        const whose = brief?.person?.id;
        let view = null;
        try { view = whose ? await choresIo.today() : null; } catch { view = null; }
        const due = choresFor(view, whose);
        node.hidden = !due.length;
        list.replaceChildren(...due.map((c) => {
          const done = button(t('phone.chores.done'), async () => {
            done.disabled = true;
            haptic('success', win);
            try { await choresIo.done(c.id, true); } catch { done.disabled = false; return; }
            read();
          });
          return row({ glyph: 'checkboxMarked', name: c.name ?? '', sub: choreLine(c, view?.money ? view.currency : null), end: [done] }).node;
        }));
      };
      screen.refresh.push(read);
      read();
      return node;
    },

    inbox(screen) {
      const list = el('div', { class: 'hd-app__rows' });
      const paint = () => {
        const messages = getMessages().slice(0, 10);
        list.replaceChildren(...(messages.length
          ? messages.map((m) => row({ glyph: 'inbox', name: m.masked ? t('app.privateMessage') : String(m.text ?? ''), sub: m.from ? String(m.from) : '' }).node)
          : [row({ glyph: 'inbox', name: t('app.noMessages') }).node]));
      };
      screen.paints.push(paint);
      screen.ends.push(onMessages(paint));
      return el('section', { class: 'hd-app__group', attrs: { 'aria-label': t('app.section.inbox') },
        children: [el('h2', { class: 'hd-app__group-title', text: t('app.section.inbox') }), list,
          el('div', { class: 'hd-app__rows', children: [row({ glyph: 'list', name: t('app.openInbox'), open: () => w.openPath?.('inbox') }).node] })] });
    },

    message() {
      const rowsOut = [
        row({ glyph: 'phone', name: t('app.reachGrownUp'), open: () => w.openPath?.('intercom') }).node,
        w.canSendPhoto?.() ? row({ glyph: 'camera', name: t('window.menu.sendPhoto'), open: (event) => w.openSendPhoto?.(null, event?.currentTarget) }).node : null,
      ].filter(Boolean);
      return group(t('app.section.message'), rowsOut, 'is-big');
    },

    car(screen) {
      const car = config.car;
      if (!car) return null;
      const r = row({ glyph: 'car', name: car.name ?? t('app.car'), open: () => w.openCar?.() });
      screen.paints.push((states) => {
        const read = (id) => (id && states?.[id] && !['unavailable', 'unknown'].includes(states[id].state) ? states[id] : null);
        const battery = read(car.battery);
        const range = read(car.range);
        setText(r.subNode, [battery ? `${Math.round(Number(battery.state))}%` : '', range ? `${Math.round(Number(range.state))} ${range.attributes?.unit_of_measurement ?? ''}`.trim() : ''].filter(Boolean).join(' · '));
      });
      return group('', [r.node]);
    },
  };

  const knownShare = () => knownCapabilities(win).has('share') || typeof win.navigator?.share === 'function';

  function rootSpec(tab) {
    return {
      title: tabTitle(tab),
      key: tab.id,
      build(screen) {
        screen.refresh = [];
        const built = tab.sections.map((name) => SECTION[name]?.(screen)).filter(Boolean);
        if (!info.preview && tab.kind === 'home') built.unshift(timersGroup(screen));
        screen.body.append(...(built.length ? built : [el('p', { class: 'hd-app__empty', text: t('app.tabEmpty') })]));
      },
    };
  }

  /* --- a room's page: its lights one by one, its scenes, blinds, speakers; a swipe for the next room --- */
  function roomSpec(at, list) {
    const room = list[at];
    return {
      title: room.label ?? '',
      build(screen) {
        screen.refresh = [];
        const lights = (room.lights ?? []).slice(0, ROOM_LIGHTS_MAX);
        const parts = [];
        if (lights.length) parts.push(group(t('app.section.lights'), lights.map((id) => entityRow(id, screen))));
        if (room.scenes?.length) {
          parts.push(group(t('app.scenes'), [el('div', { class: 'hd-app__chips', children: room.scenes.map((s) => el('button', {
            class: 'hd-app__chip', attrs: { type: 'button', 'data-control': '' }, text: s.label ?? nameOf(s.entity),
            on: { click: () => { haptic('success', win); call('scene', 'turn_on', { target: { entity_id: s.entity } }); w.showNote?.(`${isolate(room.label)}: ${isolate(s.label ?? '')}`, 'info'); } },
          })) })]));
        }
        if (room.covers?.length) parts.push(group(t('app.blinds'), room.covers.map((id) => entityRow(id, screen))));
        const media = (room.media ?? []).map((m) => m.entity).filter(Boolean);
        if (media.length) parts.push(group(t('app.section.speakers'), media.map((id, i) => entityRow(id, screen, { name: room.media[i].label || null }))));
        if (room.fans?.length) parts.push(group(t('app.fans'), room.fans.map((id) => entityRow(id, screen))));
        const guest = guestRoomFor(room, w.live.registry);
        if (guest) parts.push(group('', [guestRow(guest.id, room, screen)]));
        parts.push(group('', [row({ glyph: 'tune', name: t('app.everythingInRoom'), open: () => w.openRoom?.(room, null) }).node]));
        if (list.length > 1) {
          const prev = list[(at - 1 + list.length) % list.length];
          const next = list[(at + 1) % list.length];
          parts.push(el('div', { class: 'hd-app__pager', children: [
            pagerBtn('chevronLeft', prev.label ?? '', () => replaceTop(roomSpec((at - 1 + list.length) % list.length, list), 'is-popped')),
            pagerBtn('chevronRight', next.label ?? '', () => replaceTop(roomSpec((at + 1) % list.length, list), 'is-pushed')),
          ] }));
          swipeBetween(screen, () => replaceTop(roomSpec((at + 1) % list.length, list), 'is-pushed'), () => replaceTop(roomSpec((at - 1 + list.length) % list.length, list), 'is-popped'));
        }
        screen.body.append(...parts);
      },
    };
  }
  const openRoom = (at, list) => push(roomSpec(at, list));

  /** A sideways swipe on a page: the next or the previous of its kind (the buttons under it do the same). */
  function swipeBetween(screen, next, prev) {
    let start = null;
    const down = (e) => {
      // Not from the left edge: that is the phone's own back swipe.
      if (e.touches.length !== 1 || e.touches[0].clientX < 28) { start = null; return; }
      start = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    };
    const up = (e) => {
      if (!start) return;
      const dx = e.changedTouches[0].clientX - start.x;
      const dy = e.changedTouches[0].clientY - start.y;
      start = null;
      if (Math.abs(dx) > 80 && Math.abs(dy) < 40) (dx < 0 ? next : prev)();
    };
    screen.body.addEventListener('touchstart', down, { passive: true });
    screen.body.addEventListener('touchend', up, { passive: true });
  }

  /** The mini player's tap: the Music tab where the layout has one, else a Now playing page. */
  function openNowPlaying() {
    const music = layout.tabs.find((tab) => tab.kind === 'music');
    if (music) {
      selectTab(music.id);
      const stack = stacks.get(music.id);
      while (stack.length > 1) endScreen(stack.pop());
      show(stack[0]);
      pagesChanged();
      return true;
    }
    push({ title: t('app.section.nowplaying'), build: (screen) => {
      screen.body.append(SECTION.nowplaying(screen), SECTION.speakers(screen), SECTION.queue(screen));
    } });
    return true;
  }

  /* --- Edit: the person's own layout, kept as they change it --- */
  let saveTimer = null;
  let saving = Promise.resolve();
  function save(next) {
    layout = next;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saving = saving.then(() => (w.live.api?.saveAppLayout ?? saveLayout)(layout)).then((answer) => {
        if (answer?.layout) layout = answer.layout;
      }, () => w.showNote?.(t('app.notSaved'), 'warning'));
    }, SAVE_MS);
  }

  const sectionName = (name) => t(`app.section.${name}`);

  /** A list a person reorders: drag by the grip, or the arrows beside it; the minus takes one out. */
  function orderList(given, { label, onChange, nameOf: say, open = null }) {
    let items = given;
    const list = el('div', { class: ['hd-app__rows', 'is-editing'], attrs: { role: 'list', 'aria-label': label } });
    const draw = () => {
      list.replaceChildren(...items.map((item, at) => {
        const grip = el('span', { class: 'hd-app__grip', attrs: { 'aria-hidden': 'true' }, children: [iconEl(ICONS.grip, { size: 22 })] });
        const upBtn = el('button', { class: 'hd-app__mini-btn', attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.moveUp', { name: say(item) }) }, children: [iconEl(ICONS.chevronUp, { size: 20 })], on: { click: () => change(moved(items, at, at - 1)) } });
        const downBtn = el('button', { class: 'hd-app__mini-btn', attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.moveDown', { name: say(item) }) }, children: [iconEl(ICONS.chevronDown, { size: 20 })], on: { click: () => change(moved(items, at, at + 1)) } });
        upBtn.disabled = at === 0;
        downBtn.disabled = at === items.length - 1;
        const remove = el('button', { class: ['hd-app__mini-btn', 'is-remove'], attrs: { type: 'button', 'data-control': '', 'aria-label': t('app.remove', { name: say(item) }) }, children: [iconEl(ICONS.minus, { size: 20 })], on: { click: () => change(items.filter((_, i) => i !== at)) } });
        const r = row({ name: say(item), open: open ? () => open(item, at) : null, end: [upBtn, downBtn, remove] });
        r.node.prepend(grip);
        r.node.setAttribute('role', 'listitem');
        dragBy(grip, r.node, at);
        return r.node;
      }));
    };
    function change(next) {
      items = next;
      haptic('light', win);
      onChange(items);
      draw();
    }
    /* Drag by the grip: the row follows the finger and the others make way where it would land. */
    function dragBy(grip, node, at) {
      grip.addEventListener('pointerdown', (event) => {
        event.preventDefault();
        grip.setPointerCapture?.(event.pointerId);
        const rowsNow = [...list.children];
        const tops = rowsNow.map((n) => n.getBoundingClientRect());
        const startY = event.clientY;
        let to = at;
        node.classList.add('is-dragging');
        const onMove = (e) => {
          const dy = e.clientY - startY;
          node.style.transform = `translateY(${dy}px)`;
          const mid = tops[at].top + tops[at].height / 2 + dy;
          to = tops.findIndex((r) => mid < r.top + r.height / 2);
          if (to < 0) to = rowsNow.length - 1;
          if (to > at) to = Math.max(at, to - (mid < tops[to].top + tops[to].height / 2 ? 1 : 0));
        };
        const onUp = () => {
          grip.removeEventListener('pointermove', onMove);
          grip.removeEventListener('pointerup', onUp);
          grip.removeEventListener('pointercancel', onUp);
          node.classList.remove('is-dragging');
          node.style.transform = '';
          if (to !== at) change(moved(items, at, to));
        };
        grip.addEventListener('pointermove', onMove);
        grip.addEventListener('pointerup', onUp);
        grip.addEventListener('pointercancel', onUp);
      });
    }
    draw();
    return list;
  }

  function openEditor() {
    const draft = () => structuredCloneSafe(layout);
    push({ title: t('app.editTitle'), build(screen) {
      const tabsList = () => orderList(layout.tabs, {
        label: t('app.tabsLabel'),
        nameOf: (tab) => tabTitle(tab),
        onChange: (tabs) => {
          if (!tabs.length) { w.showNote?.(t('app.needOneTab'), 'warning'); redraw(); return; }
          save({ ...draft(), tabs, first: fixFirst(tabs) });
          rebuildShell();
          redraw();
        },
        open: (tab) => editTab(tab.id),
      });
      const fixFirst = (tabs) => {
        const ids = tabs.map((tab) => tab.id);
        return { home: ids.includes(layout.first?.home) ? layout.first.home : ids[0], away: ids.includes(layout.first?.away) ? layout.first.away : ids[0] };
      };
      const addTab = el('div', { class: 'hd-app__chips' });
      const templates = group(t('app.startOver'), info.templates.map((tpl) => row({ glyph: TAB_LOOK[tpl.tabs?.[0]]?.[0] ?? 'star', name: t(`app.template.${tpl.id}`), sub: t(`app.template.${tpl.id}.about`), open: () => resetTo(tpl.id) }).node));
      const holder = el('div', { class: 'hd-app__stack' });
      function redraw() {
        const free = info.tabKinds.filter((kind) => kind === 'custom' || !layout.tabs.some((tab) => tab.kind === kind));
        addTab.replaceChildren(...(layout.tabs.length >= info.maxTabs ? [el('p', { class: 'hd-app__hint', text: t('app.tabsFull', { count: info.maxTabs }) })] : free.map((kind) => el('button', {
          class: 'hd-app__chip', attrs: { type: 'button', 'data-control': '' },
          children: [iconEl(ICONS.plus, { size: 18 }), el('span', { text: t(TAB_LOOK[kind][1]) })],
          on: { click: () => newTab(kind) },
        }))));
        holder.replaceChildren(group(t('app.tabsLabel'), [tabsList()]), group(t('app.addTab'), [addTab]),
          group(t('app.section.favorites'), [row({ glyph: 'star', name: t('app.editFavorites'), sub: t('app.favoritesCount', { count: (layout.favorites ?? []).length }), open: () => openFavorites() }).node]),
          templates);
      }
      function newTab(kind) {
        if (kind === 'custom') {
          askTitle((title) => addTabOf(kind, title));
          return;
        }
        addTabOf(kind, '');
      }
      function addTabOf(kind, title) {
        const base = kind === 'custom' ? 'mine' : kind;
        let id = base;
        for (let n = 2; layout.tabs.some((tab) => tab.id === id); n += 1) id = `${base}-${n}`;
        const sections = { home: ['status', 'favorites'], rooms: ['rooms'], music: ['nowplaying', 'speakers', 'queue', 'browse'], cameras: ['cameras'], security: ['security'], inbox: ['inbox'], custom: ['favorites'] }[kind];
        save({ ...draft(), tabs: [...layout.tabs, { id, kind, title, sections }] });
        rebuildShell();
        redraw();
      }
      screen.redraw = redraw;
      redraw();
      screen.body.append(holder);
    } });
  }

  /** One tab's sections in order, what can be added, and whether it opens first. */
  function editTab(id) {
    push({ title: tabTitle(layout.tabs.find((tab) => tab.id === id)), build(screen) {
      const holder = el('div', { class: 'hd-app__stack' });
      const redraw = () => {
        const tab = layout.tabs.find((each) => each.id === id);
        if (!tab) return;
        const list = orderList(tab.sections, {
          label: t('app.sectionsLabel'),
          nameOf: sectionName,
          onChange: (sections) => {
            save({ ...structuredCloneSafe(layout), tabs: layout.tabs.map((each) => (each.id === id ? { ...each, sections } : each)) });
            rebuildShell();
            redraw();
          },
        });
        const free = info.sections.filter((s) => !tab.sections.includes(s));
        const add = el('div', { class: 'hd-app__chips', children: free.map((s) => el('button', {
          class: 'hd-app__chip', attrs: { type: 'button', 'data-control': '' },
          children: [iconEl(ICONS.plus, { size: 18 }), el('span', { text: sectionName(s) })],
          on: { click: () => {
            save({ ...structuredCloneSafe(layout), tabs: layout.tabs.map((each) => (each.id === id ? { ...each, sections: [...each.sections, s] } : each)) });
            rebuildShell();
            redraw();
          } },
        })) });
        const firstRow = (where) => {
          const sw = toggle(t(`app.firstWhen.${where}`), () => {
            save({ ...structuredCloneSafe(layout), first: { ...layout.first, [where]: id } });
            redraw();
          });
          setSwitch(sw, layout.first?.[where] === id);
          return row({ name: t(`app.firstWhen.${where}`), end: [sw] }).node;
        };
        holder.replaceChildren(group(t('app.sectionsLabel'), [list]), group(t('app.addSection'), [add]), group(t('app.opensFirst'), [firstRow('home'), firstRow('away')]));
      };
      redraw();
      screen.body.append(holder);
    } });
  }

  /** Favorites: those pinned, in order, and a star on everything else the board has. */
  function openFavorites() {
    push({ title: t('app.section.favorites'), build(screen) {
      const holder = el('div', { class: 'hd-app__stack' });
      const redraw = () => {
        const pinned = layout.favorites ?? [];
        const list = orderList(pinned, {
          label: t('app.section.favorites'),
          nameOf: (id) => nameOf(id),
          onChange: (favorites) => { save({ ...structuredCloneSafe(layout), favorites }); rebuildShell(); redraw(); },
        });
        const others = pinnable(config, rooms(), w.live.states, info.kid).filter((id) => !pinned.includes(id));
        const add = others.map((id) => row({ glyph: 'star', name: nameOf(id), sub: stateWords(w.live.states?.[id]), end: [button(t('app.pin'), () => {
          save({ ...structuredCloneSafe(layout), favorites: [...(layout.favorites ?? []), id] });
          haptic('success', win);
          rebuildShell();
          redraw();
        })] }).node);
        holder.replaceChildren(group(t('app.pinned'), [pinned.length ? list : row({ name: t('app.favorites.none') }).node]), group(t('app.addFavorites'), add));
      };
      redraw();
      screen.body.append(holder);
    } });
  }

  /** A tab of their own's title, asked in a sheet (a web view has no prompt of its own). */
  function askTitle(then) {
    openSheet({ title: t('app.customTitle'), build(body) {
      const input = el('input', { class: 'hd-app__input', attrs: { type: 'text', maxlength: '24', enterkeyhint: 'done', 'aria-label': t('app.customTitle') } });
      const ok = button(t('app.addTab'), () => {
        const title = input.value.trim().slice(0, 24);
        if (!title) { input.focus(); return; }
        sheetOpen?.close();
        then(title);
      }, 'is-primary');
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') ok.click(); });
      body.append(input, ok);
    } });
  }

  function resetTo(template) {
    openSheet({ title: t('app.startOverAsk', { name: t(`app.template.${template}`) }), build(body) {
      body.append(el('p', { class: 'hd-app__hint', text: t('app.startOverHint') }), button(t('app.startOverDo'), () => {
        sheetOpen?.close();
        startOver(template);
      }, 'is-primary'));
    } });
  }

  async function startOver(template) {
    try {
      const answer = await (w.live.api?.resetAppLayout ?? resetLayout)(template);
      if (answer?.layout) relayout(answer.layout);
      haptic('success', win);
    } catch {
      w.showNote?.(t('app.notSaved'), 'warning');
    }
  }

  /** The tabs drawn again after an edit, keeping the editor's pages in front. */
  function rebuildShell() {
    buildTabs();
    for (const [id, stack] of stacks) {
      if (id === current) continue;
      for (const screen of stack) endScreen(screen);
      stacks.delete(id);
    }
    const stack = stacks.get(current);
    if (stack && layout.tabs.some((tab) => tab.id === current)) {
      endScreen(stack[0]);
      stack[0] = makeScreen(rootSpec(layout.tabs.find((tab) => tab.id === current)));
    }
    syncTabs();
  }

  /* --- pull to refresh, where the page itself would not (the app; a home-screen app) --- */
  const pulls = Boolean(win.HomeframeApp) || Boolean(win.matchMedia?.('(display-mode: standalone)')?.matches);
  if (pulls) {
    let from = null;
    let dist = 0;
    const onStart = (e) => { from = scrollY() <= 0 && depth() === 0 && !sheetOpen ? e.touches[0].clientY : null; dist = 0; };
    const onMove = (e) => {
      if (from === null) return;
      dist = Math.max(0, e.touches[0].clientY - from);
      pull.style.setProperty('--hd-app-pull', `${Math.min(dist, PULL_PX * 1.4)}px`);
      pull.classList.toggle('is-ready', dist >= PULL_PX);
    };
    const onEnd = () => {
      if (from === null) return;
      from = null;
      pull.style.removeProperty('--hd-app-pull');
      if (dist >= PULL_PX) refreshAll();
      pull.classList.remove('is-ready');
    };
    doc.addEventListener('touchstart', onStart, { passive: true });
    doc.addEventListener('touchmove', onMove, { passive: true });
    doc.addEventListener('touchend', onEnd, { passive: true });
    cleanups.push(() => {
      doc.removeEventListener('touchstart', onStart);
      doc.removeEventListener('touchmove', onMove);
      doc.removeEventListener('touchend', onEnd);
    });
  }
  function refreshAll() {
    haptic('medium', win);
    pull.classList.add('is-busy');
    const screen = top();
    briefOnce(true);
    Promise.allSettled([controller.refresh(), askWhere(), ...(screen?.refresh ?? []).map((fn) => fn())]).then(() => {
      pull.classList.remove('is-busy');
      if (screen) for (const paint of screen.paints) paint(w.live.states ?? {});
    });
  }

  /* --- turning the phone: the same rows at the top, the same sheet open --- */
  let anchor = null;
  let anchorQueued = false;
  const noteAnchor = () => {
    if (anchorQueued) return;
    anchorQueued = true;
    win.requestAnimationFrame?.(() => {
      anchorQueued = false;
      const groups = top()?.body.children ?? [];
      for (const node of groups) {
        const box = node.getBoundingClientRect();
        if (box.bottom > 0) { anchor = { node, offset: box.top }; return; }
      }
    });
  };
  const onTurn = () => {
    if (!anchor?.node?.isConnected || scrollY() <= 0) return;
    win.requestAnimationFrame?.(() => {
      const box = anchor.node.getBoundingClientRect();
      views.scrollTop += box.top - anchor.offset;
    });
  };
  views.addEventListener('scroll', noteAnchor, { passive: true });
  win.addEventListener?.('resize', onTurn);
  cleanups.push(() => {
    views.removeEventListener('scroll', noteAnchor);
    win.removeEventListener?.('resize', onTurn);
  });

  /* --- home or away (#400): the tab for where they are, if they have not gone anywhere yet --- */
  function follow(next) {
    if (released || info.preview || (next !== 'home' && next !== 'away') || next === where) return;
    where = next;
    // A remount (a republish) starts from here, not from the boot's answer.
    given.where = next;
    house = house.map((p) => (p.me ? { ...p, where: next } : p));
    given.house = house;
    paintPhone(w.live.states ?? {});
    if (settled || depth() > 0 || sheetOpen || scrollY() > 0) return;
    selectTab(firstTab(layout, where));
  }
  async function askWhere() {
    const got = info.preview ? null : await w.live.api?.appLayout?.();
    if (!got || released) return;
    house = withMine(got.house);
    unsure = got.unsure === true;
    houseTimers.takeHouseTimers(got.timers);
    Object.assign(given, { house, unsure });
    follow(appWhere(win) ?? got.where);
    paintPhone(w.live.states ?? {});
  }
  cleanups.push(onAppWhere((next) => {
    follow(next);
    // Just turned on: who is home is asked for once the server was told.
    if (!info.preview && !house.some((p) => p.me)) timers.push(setTimeout(() => askWhere().catch(() => {}), 4000));
  }, win));
  let hiddenAt = 0;
  const onVisible = () => {
    if (doc.visibilityState === 'hidden') {
      hiddenAt = Date.now();
      settled = false;
    } else if (hiddenAt && Date.now() - hiddenAt > WHERE_AFTER_MS) {
      hiddenAt = 0;
      askWhere().catch(() => {});
    }
  };
  doc?.addEventListener?.('visibilitychange', onVisible);
  cleanups.push(() => doc?.removeEventListener?.('visibilitychange', onVisible));

  /* --- paint and release ---------------------------------------------------- */
  function paintPhone(states) {
    const screen = top();
    if (screen) for (const paint of screen.paints) paint(states);
    if (sheetOpen) for (const paint of sheetOpen.paints) paint(states);
    player.paint(states);
  }
  const stopAway = onHaAway(() => paintPhone(w.live.states));

  function releasePhone() {
    released = true;
    root.classList.remove('leaves-corner');
    stopAway();
    clearTimeout(saveTimer);
    titleWatch?.disconnect();
    sheetOpen?.close(true);
    pagesHandle?.end();
    for (const stack of stacks.values()) for (const screen of stack) endScreen(screen);
    for (const end of cleanups) end();
    for (const timer of timers) clearInterval(timer);
    player.destroy();
    const others = [...(doc?.querySelectorAll?.('.hd-win--phone') ?? [])].filter((n) => n !== root);
    if (!others.length && html?.__hdPhoneRoot === root) html.classList.remove('hd-phone', 'hd-app');
  }

  buildTabs();
  selectTab(firstTab(layout, where));
  Object.assign(w, { paintPhone, releasePhone, appLayout: () => layout });
}

/** A copy of a layout to change (structuredClone where the engine has it). */
function structuredCloneSafe(value) {
  return typeof structuredClone === 'function' ? structuredClone(value) : JSON.parse(JSON.stringify(value));
}
