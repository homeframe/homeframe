/**
 * The words of small parts that load on demand (#307): a forecast day's sheet,
 * a washer's countdown, the car's remote start and a tile's menu
 * (i18n/<tag>/ondemand.json). Registered when one of those parts loads, not in
 * screens.json, which every screen loads at start (NFR-2).
 */

import { loadCatalogs, registerCatalog, registerCatalogLoaders } from './i18n.js';
import words from '../i18n/en/ondemand.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/ondemand.json', '!../i18n/en/**'], { import: 'default' }));

/** The words of the language this screen speaks, fetched once (English is here already). */
export function ondemandWords() {
  return loadCatalogs().catch(() => {});
}

// Asked for as the part loads: a screen in Arabic says its parts in Arabic
// from their next paint, not in English until something else fetched them.
ondemandWords();
