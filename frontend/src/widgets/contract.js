/**
 * The widget contract — FR-W-1, FR-W-16.
 *
 * A widget is a plain object with a `render(ctx) → HTMLElement`. Deliberately
 * not a class, not a component, and not tied to any framework: §13.1 requires
 * the *same module* to run inside the vanilla runtime on a Pi and inside the
 * React builder on a laptop. The React admin wraps `render()` in a ref; the
 * runtime calls it directly. Neither knows about the other.
 *
 * That constraint is also what makes FR-W-16 (add a widget without touching
 * core) achievable: a third-party widget only has to produce this shape.
 *
 * `update(element, ctx)` is optional but strongly preferred. §7½ requires a
 * "small, stable DOM" that updates only the widgets whose entities changed and
 * avoids full re-renders. A widget that implements `update` gets its existing
 * element patched in place; one that does not is re-rendered wholesale, which
 * works but throws away DOM (and any in-progress drag) on every state tick.
 *
 * The render context:
 *   ctx.config       widget config from the dashboard JSON
 *   ctx.state        current HA state for the primary entity (may be null)
 *   ctx.states       all states this dashboard is subscribed to
 *   ctx.callService  (domain, service, {target, serviceData}) → Promise
 *   ctx.mode         'runtime' | 'builder' | 'preview'
 *   ctx.openMoreInfo (entityId) → void
 *   ctx.hass         { registry lookups, formatting helpers }
 */

import { t } from '../core/i18n.js';

export const WIDGET_CATEGORIES = ['entity', 'system'];

/** Config field types the auto-generated admin form knows how to render (FR-B-4). */
export const FIELD_TYPES = [
  'entity',
  'entity-list',
  // A reference to a stored group rather than a list of entities. Its own type
  // because the picker is a different question — "which group", not "which
  // entities" — and because the value is an id the server resolves, so an
  // entity-list picker would let somebody put an entity id where a group
  // reference belongs and produce a card that silently controls nothing.
  'group',
  'text',
  'number',
  'boolean',
  'select',
  'icon',
  'color',
  'action',
];

/**
 * Validate a widget module against the contract.
 * Used by the conformance test (FR-W-1) and by the plugin loader (FR-W-16),
 * so a broken third-party widget is rejected with a reason rather than
 * throwing somewhere deep in a render pass on a panel.
 *
 * @returns {string[]} problems; empty means conformant
 */
export function validateWidget(widget) {
  const problems = [];
  const need = (condition, message) => {
    if (!condition) problems.push(message);
  };

  need(widget && typeof widget === 'object', 'widget must be an object');
  if (!widget || typeof widget !== 'object') return problems;

  need(typeof widget.type === 'string' && widget.type.length > 0, 'type must be a non-empty string');
  need(typeof widget.displayName === 'string' && widget.displayName.length > 0,
    'displayName must be a non-empty string');
  need(WIDGET_CATEGORIES.includes(widget.category),
    `category must be one of ${WIDGET_CATEGORIES.join(' | ')}`);
  need(typeof widget.render === 'function', 'render(ctx) must be a function');

  const size = widget.defaultSize;
  need(size && Number.isInteger(size.w) && Number.isInteger(size.h) && size.w > 0 && size.h > 0,
    'defaultSize must be { w, h } positive integers');

  if (widget.minSize) {
    need(Number.isInteger(widget.minSize.w) && Number.isInteger(widget.minSize.h),
      'minSize must be { w, h } integers');
  }
  if (widget.maxSize) {
    need(Number.isInteger(widget.maxSize.w) && Number.isInteger(widget.maxSize.h),
      'maxSize must be { w, h } integers');
  }
  if (widget.minSize && widget.defaultSize) {
    need(widget.defaultSize.w >= widget.minSize.w && widget.defaultSize.h >= widget.minSize.h,
      'defaultSize must be at least minSize');
  }

  need(Array.isArray(widget.configSchema), 'configSchema must be an array');
  if (Array.isArray(widget.configSchema)) {
    widget.configSchema.forEach((field, index) => {
      need(field && typeof field.key === 'string' && field.key.length > 0,
        `configSchema[${index}].key must be a non-empty string`);
      need(field && FIELD_TYPES.includes(field.type),
        `configSchema[${index}].type must be one of ${FIELD_TYPES.join(' | ')}`);
      need(field && typeof field.label === 'string' && field.label.length > 0,
        `configSchema[${index}].label must be a non-empty string`);
    });
  }

  if (widget.category === 'entity') {
    need(Array.isArray(widget.supportedDomains),
      'entity widgets must declare supportedDomains (drives the entity picker)');
  }

  // There is deliberately no `onAction` hook in this contract. One existed,
  // validated here and defined by three widgets, and nothing in the runtime
  // ever called it — the taps those widgets promised to handle traveled
  // wireActions → runAction instead, and the promises (optimism, a confirm)
  // silently did not exist. A hook the contract names is a hook an author
  // will trust; the action path is `runAction` (core/actions.js), and a
  // widget with a bespoke tap exposes it as an action (ctx.openDimmer,
  // ctx.toggleGroup, …) the way every current widget does.
  if (widget.update !== undefined) {
    need(typeof widget.update === 'function', 'update must be a function when present');
  }

  return problems;
}

/**
 * Normalize a widget spec, filling in contract defaults.
 * Throws on a non-conformant widget: a malformed widget must fail at
 * registration, not on a panel at 3am.
 */
export function defineWidget(spec) {
  const problems = validateWidget(spec);
  if (problems.length) {
    throw new Error(
      `Widget "${spec?.type ?? '<unknown>'}" does not satisfy the contract:\n  - ${problems.join('\n  - ')}`,
    );
  }

  return {
    minSize: { w: 1, h: 1 },
    maxSize: { w: 48, h: 48 },
    supportedDomains: [],
    configSchema: [],
    ...spec,
  };
}

/** The default config for a widget, derived from its schema. */
export function defaultConfig(widget) {
  const config = {};
  for (const field of widget.configSchema ?? []) {
    if (field.default !== undefined) config[field.key] = field.default;
  }
  return config;
}

/** An id's words in the house's language, or the English when it has none. */
function said(id, english) {
  if (!id) return english;
  const words = t(id);
  return words === id ? english : words;
}

/**
 * A widget's name, or one of its settings' labels, in the house's language.
 * The schema keeps its English (`displayName`, `label`: the contract wants
 * them, and a plugin has no catalog); a built-in one that has words in a
 * catalog names the id too (`displayNameKey`, `labelKey`), and this reads that
 * id when it can. Looked up when asked, never at load: the language is not
 * known until the catalogs are.
 *
 * `widgetWords(widget, 'description')` is the widget's `description` the same
 * way (`descriptionKey`), '' when it has none. `widgetWords(field, 'options')`
 * is a select's choices, `[{ value, label }]`: each value's label from the
 * field's `optionLabels` (`{ [value]: { label, labelKey } }`), the value itself
 * when it has none.
 * @param {{ displayName?: string, displayNameKey?: string, label?: string, labelKey?: string,
 *   description?: string, descriptionKey?: string, options?: string[],
 *   optionLabels?: Record<string, { label: string, labelKey?: string }> }} item
 * @param {'name' | 'description' | 'options'} [part]
 */
export function widgetWords(item, part = 'name') {
  if (part === 'description') return said(item.descriptionKey, item.description ?? '');
  if (part === 'options') {
    return (item.options ?? []).map((value) => {
      const words = item.optionLabels?.[value];
      return { value, label: words ? said(words.labelKey, words.label) : String(value) };
    });
  }
  return said(item.displayNameKey ?? item.labelKey, item.displayName ?? item.label ?? '');
}
