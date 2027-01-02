/** What this browser says of itself: its language and its time zone. */

import { deviceLocales, LANGUAGES } from '../../src/core/i18n.js';

/** This browser's own time zone, or nothing when it does not say. */
export function browserZone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}

/**
 * The language Homeframe has words for that this browser asks for first, as the
 * picker lists it ("de-AT" is "de"); nothing for English (a Pi's browser says
 * en-GB out of the box, core/locale.js) or a language without words.
 */
export function browserLanguage(asked: string | undefined = deviceLocales()[0]): string | undefined {
  const [lang = '', ...parts] = (asked ?? '').split(/[-_]/);
  const base = lang.toLowerCase();
  if (!base || base === 'en') return undefined;
  const traditional = base === 'zh' && !parts.includes('Hans') && parts.some((part) => /^(Hant|TW|HK|MO)$/i.test(part));
  const tag = traditional ? 'zh-Hant' : base;
  return LANGUAGES.some((language) => language.tag === tag) ? tag : undefined;
}
