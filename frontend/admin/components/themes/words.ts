/**
 * The words the theme pages use for a theme's parts. A theme file names its
 * tokens and axes for code (`on_accent`, `chrome`); people choose "Text on
 * the accent" and "Cards". One table, so the gallery, the editor, Compare and
 * the contrast list never name the same thing two ways.
 */

import type { ThemeStage } from '../../api/themes';
import { t } from '../../../src/core/i18n.js';

/**
 * A table of words whose values are said from the catalog when they are read,
 * not when this module loads (the language may not have arrived yet).
 */
function words(ids: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, id] of Object.entries(ids)) Object.defineProperty(out, key, { enumerable: true, get: () => t(id) });
  return out;
}

export const STAGE_WORDS = words({
  day: 'admin.themes.stage.day', evening: 'admin.themes.stage.evening', night: 'admin.themes.stage.night', resting: 'admin.themes.stage.resting',
}) as Record<ThemeStage, string>;

/** The bundled faces (backend themes/schema.py FONTS), closed. Typeface names are not translated. */
export const FONTS: Array<{ value: string; label: string }> = [
  { value: 'plus-jakarta-sans', label: 'Plus Jakarta Sans' },
  { value: 'geist', label: 'Geist' },
  { value: 'geist-mono', label: 'Geist Mono' },
  { value: 'newsreader', label: 'Newsreader' },
  { value: 'atkinson-hyperlegible-next', label: 'Atkinson Hyperlegible' },
  { value: 'fredoka', label: 'Fredoka' },
  { value: 'cormorant-garamond', label: 'Cormorant Garamond' },
];

/** A stage's colors, in the order the editor lists them. */
export const COLOUR_WORDS = words({
  paper: 'admin.themes.colour.paper',
  card: 'admin.themes.colour.card',
  ink: 'admin.themes.colour.ink',
  dim: 'admin.themes.colour.dim',
  accent: 'admin.themes.colour.accent',
  on_accent: 'admin.themes.colour.onAccent',
  accent_text: 'admin.themes.colour.accentText',
  alert: 'admin.themes.colour.alert',
  ok: 'admin.themes.colour.ok',
  band: 'admin.themes.colour.band',
  band_ink: 'admin.themes.colour.bandInk',
  field_1: 'admin.themes.colour.field1',
  field_2: 'admin.themes.colour.field2',
  art_1: 'admin.themes.colour.art1',
  art_2: 'admin.themes.colour.art2',
  art_3: 'admin.themes.colour.art3',
  photo_tint: 'admin.themes.colour.photoTint',
  paper_2: 'admin.themes.colour.paper2',
  card_2: 'admin.themes.colour.card2',
  card_raised: 'admin.themes.colour.cardRaised',
  border: 'admin.themes.colour.border',
  rule: 'admin.themes.colour.rule',
});

export const MAIN_COLOURS = ['paper', 'card', 'ink', 'dim', 'accent', 'on_accent', 'accent_text', 'alert', 'ok'] as const;

export const HUE_WORDS = words({
  light: 'admin.themes.hue.light', cover: 'admin.themes.hue.cover', presence: 'admin.themes.hue.presence',
  camera: 'admin.themes.hue.camera', climate: 'admin.themes.hue.climate', media: 'admin.themes.hue.media',
});

type Options = Array<{ value: string; label: string }>;
/** Choices, each with the catalog id of its label (said when it is read). */
const opts = (pairs: Array<[string, string]>): Options =>
  pairs.map(([value, id]) => ({ value, get label() { return t(`admin.themes.option.${id}`); } }));

type Axis = { key: string; label: string; options: Options; hint?: string };
/** An axis: its name and its hint from the catalog (`admin.themes.axis.<id>`, `.hint`), when they are read. */
const axis = (key: string, id: string, options: Options, hint = false): Axis => ({
  key,
  get label() { return t(`admin.themes.axis.${id}`); },
  options,
  ...(hint ? { get hint() { return t(`admin.themes.axis.${id}.hint`); } } : {}),
});

/** The closed axes (§16.4), each with its plain name and its choices. */
export const AXES: Axis[] = [
  axis('chrome', 'chrome', opts([['flat', 'flat'], ['outlined', 'outlined'], ['raised', 'raised'], ['glass', 'glass'], ['paper', 'paper'], ['borderless', 'noEdge']])),
  axis('surface', 'surface', opts([['solid', 'solid'], ['gradient', 'glow'], ['texture', 'texture'], ['photo', 'photo'], ['ambient', 'art']])),
  axis('art', 'art', opts([['none', 'none'], ['bloom', 'bloom'], ['horizon', 'horizon']])),
  axis('layout', 'layout', opts([['grid', 'grid'], ['hero', 'oneBigTile'], ['dense', 'dense'], ['shelf', 'shelf'], ['roomy', 'roomy']])),
  axis('icons', 'icons', opts([['line', 'line'], ['filled', 'filled'], ['duotone', 'twoTone']])),
  axis('icon_weight', 'iconWeight', opts([['light', 'light'], ['regular', 'regular'], ['bold', 'bold']])),
  axis('clock', 'clock', opts([['numeric', 'numbers'], ['editorial', 'editorial'], ['analog', 'hands'], ['instrument', 'instrument'], ['minimal', 'minimal']])),
  axis('viz', 'viz', opts([['bars', 'bars'], ['rings', 'rings'], ['numeric', 'numbers'], ['dials', 'dials']])),
  axis('status', 'status', opts([['pill', 'pill'], ['dot', 'dot'], ['underline', 'underline'], ['field', 'colorField']])),
  axis('night_face', 'nightFace', opts([['dimmed', 'dimmedBoard'], ['clock', 'clock'], ['photo', 'photo'], ['ambient', 'art']])),
  axis('rest_face', 'restFace', opts([['dimmed', 'dimmedBoard'], ['clock', 'clock'], ['photo', 'photo'], ['ambient', 'art']])),
  axis('window', 'window', opts([['photos', 'overThePhotos'], ['theme', 'onTheTheme']]), true),
  axis('sheets', 'sheets', opts([['theme', 'inThemeColors'], ['window', 'neutralGlass']]), true),
  axis('tv_look', 'tvLook', opts([['theme', 'thisTheme'], ['app', 'tvOwnLook']]), true),
];

/** The two on/off axes. */
export const AXIS_SWITCHES: Array<{ key: string; label: string }> = [
  { key: 'sparklines', get label() { return t('admin.themes.switch.sparklines'); } },
  { key: 'night_framed', get label() { return t('admin.themes.switch.nightFramed'); } },
];

export const DENSITY = opts([['compact', 'compact'], ['comfortable', 'comfortable'], ['spacious', 'spacious']]);
export const MOTION = opts([['calm', 'calm'], ['snappy', 'snappy'], ['minimal', 'minimal']]);
export const VALUE_TEXT = opts([['hue', 'itsColor'], ['dim', 'quietText'], ['ink', 'textColor']]);

const TYPE_WORDS = words({
  body: 'admin.themes.type.body', display: 'admin.themes.type.display', display_weight: 'admin.themes.type.displayWeight',
  display_tracking: 'admin.themes.type.displayTracking', body_weight: 'admin.themes.type.bodyWeight',
});
const SWITCH_WORDS = words({
  tile_tint: 'admin.themes.switchName.tileTint', border_width: 'admin.themes.switchName.borderWidth', type_scale: 'admin.themes.switchName.typeScale',
  value_text: 'admin.themes.switchName.valueText', icon_disc: 'admin.themes.switchName.iconDisc',
});
const DEVICE_WORDS = words({ tv: 'admin.themes.device.tv', phone: 'admin.themes.device.phone', eink: 'admin.themes.device.eink' });

/** "tokens.stages.night.ink" → "Night: Text". For Compare with original. */
export function changeWords(path: string): string {
  const parts = path.split('.');
  if (parts[0] === 'tokens' && parts[1] === 'stages' && parts[2]) {
    const stage = STAGE_WORDS[parts[2] as ThemeStage] ?? parts[2];
    if (parts[3] === 'hues' && parts[4]) return t('admin.themes.change.stageHue', { stage, hue: HUE_WORDS[parts[4]] ?? parts[4] });
    return t('admin.themes.change.stageColour', { stage, color: COLOUR_WORDS[parts[3] ?? ''] ?? parts[3] });
  }
  if (parts[0] === 'tokens' && parts[1] === 'type') return TYPE_WORDS[parts[2] ?? ''] ?? t('admin.themes.change.type');
  if (parts[0] === 'tokens' && parts[1] === 'switches') return SWITCH_WORDS[parts[2] ?? ''] ?? t('admin.themes.change.details');
  if (parts[0] === 'tokens' && parts[1] === 'density') return t('admin.themes.change.spacing');
  if (parts[0] === 'tokens' && parts[1] === 'radius') return t('admin.themes.change.corners');
  if (parts[0] === 'tokens' && parts[1] === 'motion') return t('admin.themes.change.motion');
  if (parts[0] === 'tokens' && parts[1] === 'seasons') return t('admin.themes.change.seasons');
  if (parts[0] === 'variants') {
    return AXES.find((a) => a.key === parts[1])?.label ?? AXIS_SWITCHES.find((a) => a.key === parts[1])?.label ?? t('admin.themes.change.structure');
  }
  if (parts[0] === 'devices') return DEVICE_WORDS[parts[1] ?? ''] ?? t('admin.themes.change.devices');
  if (parts[0] === 'photo') return t('admin.themes.change.picture');
  return t('admin.themes.change.other');
}

/** A changed value, said plainly (a color shows as its swatch beside this). */
export function valueWords(value: unknown): string {
  if (value === undefined || value === null) return t('admin.themes.value.none');
  if (typeof value === 'boolean') return t(value ? 'admin.themes.value.on' : 'admin.themes.value.off');
  if (typeof value === 'string') {
    const axis = AXES.flatMap((a) => a.options).find((o) => o.value === value);
    const font = FONTS.find((f) => f.value === value);
    return font?.label ?? axis?.label ?? value;
  }
  if (typeof value === 'number') return String(value);
  return t('admin.themes.value.changed');
}

/** A contrast pair's name from the theme file, to its id in the catalog. */
const PAIR_IDS: Record<string, string> = {
  'Ink on paper': 'admin.themes.pair.inkOnPaper',
  'Ink on card': 'admin.themes.pair.inkOnCard',
  'Dim ink': 'admin.themes.pair.dimInk',
  'Accent as text': 'admin.themes.pair.accentAsText',
  'Text on the accent': 'admin.themes.pair.textOnAccent',
  'Alert as text': 'admin.themes.pair.alertAsText',
  'OK as text': 'admin.themes.pair.okAsText',
  'Ink on a tinted tile': 'admin.themes.pair.inkOnTinted',
  'Ink on the band': 'admin.themes.pair.inkOnBand',
  'Ink on glass over the photo': 'admin.themes.pair.inkOnGlass',
  'Night ink no brighter than 70%': 'admin.themes.pair.nightInk',
};

/** A contrast pair's name, in the editor's words ("Lights hue" → "Lights color"). */
export function pairWords(name: string): string {
  const hue = /^(\w+) hue$/i.exec(name);
  if (hue) return t('admin.themes.pair.hueOnCard', { hue: HUE_WORDS[hue[1]!.toLowerCase()] ?? hue[1] });
  const glyph = /^Glyph on the (\w+) hue$/.exec(name);
  if (glyph) return t('admin.themes.pair.iconOnHue', { hue: (HUE_WORDS[glyph[1]!] ?? glyph[1]!).toLowerCase() });
  // Ink on photos (#100): its three pairs, a bright and a dark photograph.
  const photo = /^(Quiet ink|Ink) on a (white|black) photo$/.exec(name);
  if (photo) {
    if (photo[2] === 'black') return t('admin.themes.pair.inkOnDarkPhoto');
    return t(photo[1] === 'Ink' ? 'admin.themes.pair.inkOnBrightPhoto' : 'admin.themes.pair.quietOnBrightPhoto');
  }
  const id = PAIR_IDS[name];
  return id ? t(id) : name;
}

/** Which color a pair's "Fix" moves, in words. */
export function tokenWords(token: string): string {
  if (token.startsWith('hues.')) return t('admin.themes.hueColor', { hue: HUE_WORDS[token.slice(5)] ?? token.slice(5) });
  return colourWords(token);
}

/** A stage color's name, by its key. */
export function colourWords(key: string): string {
  if (key === 'on_photo') return t('admin.themes.colour.onPhoto');
  return COLOUR_WORDS[key] ?? key;
}
