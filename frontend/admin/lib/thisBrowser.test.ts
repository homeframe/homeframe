import { describe, expect, it } from 'vitest';

import { browserLanguage } from './thisBrowser';

describe('the language a browser asks for', () => {
  it.each([
    ['de-AT', 'de'], ['ar-EG', 'ar'], ['sv', 'sv'], ['zh-CN', 'zh'], ['zh-TW', 'zh-Hant'], ['zh-Hans-HK', 'zh'],
    ['en-GB', undefined], ['en-US', undefined], ['fr-FR', undefined], ['', undefined],
  ])('%s is %s', (asked, tag) => {
    expect(browserLanguage(asked)).toBe(tag);
  });
});
