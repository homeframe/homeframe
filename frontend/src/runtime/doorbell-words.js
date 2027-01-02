/**
 * The doorbell's words (i18n/<tag>/doorbell.json), registered once for the
 * two parts that speak them: the ring's card (runtime/doorbell.js) and the
 * Intercom sheet's missed rings (pages/window-intercom.js). Each is an
 * on-demand chunk; whichever arrives first brings the words.
 *
 * Not in screens.json, which every screen loads at start (NFR-2).
 */

import { isolate } from '../core/format.js';
import { getLocale, loadCatalogs, registerCatalog, registerCatalogLoaders, t } from '../core/i18n.js';
import words from '../i18n/en/doorbell.json';

registerCatalog('en', words);
registerCatalogLoaders(import.meta.glob(['../i18n/*/doorbell.json', '!../i18n/en/**'], { import: 'default' }));

/** The words of the language this screen speaks, fetched once (English is here already). */
export function doorbellWords() {
  return loadCatalogs().catch(() => {});
}

/**
 * The door inside "Someone is at …", isolated. The server's `place` is English
 * ("the front door", or "the door" for a doorbell with no name of its own); in
 * another language it is the door's own name as the household wrote it
 * (`name`), or that language's word for the door (#332). Pure.
 */
export function doorPlace(place, name) {
  const said = String(place ?? '').trim();
  if (/^en\b/i.test(getLocale())) return isolate(said);
  const own = String(name ?? said.replace(/^the /, '')).trim();
  return isolate(!own || own.toLowerCase() === 'door' ? t('doorbell.theDoor') : own);
}
