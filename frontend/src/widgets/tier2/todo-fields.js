/**
 * Which details a task on a list can be given, and the button that opens them
 * (#239): what a list shows at start. The editor itself (todo-details.js) is
 * code loaded on demand, the first time a task's details open (#309).
 */

import { t } from '../../core/i18n.js';
import { ICONS } from '../../core/icons.js';
import { iconButton } from '../../parts/icon-button.js';

const UPDATE_ITEM = 4;
const DUE_DATE = 16;
const DUE_DATETIME = 32;
export const PRIORITIES = ['high', 'medium', 'low'];

/** What a task on this list can be given: `{ due, dueTime, priorities, parent }`. */
export function taskFields(state) {
  const attributes = state?.attributes ?? {};
  const features = Number(attributes.supported_features) || 0;
  const fields = Array.isArray(attributes.task_fields) ? attributes.task_fields : [];
  const writable = (features & UPDATE_ITEM) !== 0;
  const kept = Array.isArray(attributes.priorities) ? attributes.priorities : PRIORITIES;
  return {
    due: writable && (features & DUE_DATE) !== 0,
    dueTime: writable && (features & DUE_DATETIME) !== 0,
    priorities: writable && fields.includes('priority') ? PRIORITIES.filter((p) => kept.includes(p)) : [],
    parent: writable && fields.includes('parent'),
  };
}

/** Has the list any detail to set? */
export function hasDetails(fields) {
  return Boolean(fields?.due || fields?.priorities?.length || fields?.parent);
}

/** The button at a task's end that opens its details: `onOpen(item, button)`. */
export function detailsButton(item, onOpen) {
  const button = iconButton(t('todo.details.open', { item: item.summary ?? '' }), ICONS.tune, () => onOpen(item, button));
  button.classList.add('hd-todo__details');
  return button;
}
