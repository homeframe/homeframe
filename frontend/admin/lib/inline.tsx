import { Fragment, type ReactNode } from 'react';

import { t } from '../../src/core/i18n.js';

/**
 * A catalog sentence with pieces of markup inside it ("Add it as <code>name</code>.",
 * "open <On>Settings</On>"): the whole sentence is one message, so a translation
 * puts each piece where its language wants it. `slots` maps a placeholder to the
 * markup that stands in for it; `values` are the plain ones.
 */
export function inline(id: string, slots: Record<string, ReactNode>, values: Record<string, unknown> = {}): ReactNode {
  const names = Object.keys(slots);
  const marked: Record<string, unknown> = { ...values };
  names.forEach((name, index) => { marked[name] = `\u0000${index}\u0000`; });
  const parts = t(id, marked).split('\u0000');
  // Even parts are text; odd ones are a slot's index.
  return parts.map((part, index) => (
    <Fragment key={index}>{index % 2 ? slots[names[Number(part)] ?? ''] : part}</Fragment>
  ));
}
