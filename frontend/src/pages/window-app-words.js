/**
 * App mode's words (i18n/<tag>/app.json): the tabs, the sections, Edit and
 * the bottom sheets (window-app.js, one on-demand chunk). Not in the
 * screens.json every screen loads at start (NFR-2, #327).
 */

import { loadCatalogs, registerCatalog, registerCatalogLoaders } from '../core/i18n.js';
import words from '../i18n/en/app.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/app.json', '!../i18n/en/**'], { import: 'default' }));

/** The words of the language this screen speaks, fetched once (English is here already). */
export function appWords() {
  return loadCatalogs().catch(() => {});
}
