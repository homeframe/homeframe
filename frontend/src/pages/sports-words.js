/**
 * The Sports tile's words (i18n/<tag>/sports.json), registered when the
 * tile's part loads (./window-sports.js). Not in screens.json, which every
 * screen loads at start (NFR-2).
 */

import { loadCatalogs, registerCatalog, registerCatalogLoaders } from '../core/i18n.js';
import words from '../i18n/en/sports.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/sports.json', '!../i18n/en/**'], { import: 'default' }));

/** The words of the language this screen speaks, fetched once (English is here already). */
export function sportsWords() {
  return loadCatalogs().catch(() => {});
}
