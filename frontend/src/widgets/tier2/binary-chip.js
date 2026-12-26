/**
 * The binary-sensor chip (FR-W-13). Split out of `tier2.js`.
 */

import { isActive } from '../../core/format.js';
import { createTile, updateTile } from '../base.js';

export const binaryChipWidget = {
  type: 'chip',
  displayName: 'Binary chip',
  displayNameKey: 'widget.chip.name',
  category: 'entity',
  defaultSize: { w: 2, h: 1 },
  minSize: { w: 1, h: 1 },
  supportedDomains: ['binary_sensor', 'switch', 'input_boolean', 'lock', 'cover'],
  configSchema: [
    { key: 'entity_id', type: 'entity', label: 'Entity', labelKey: 'widget.entity.name', required: true },
    { key: 'name', type: 'text', label: 'Label', labelKey: 'widget.field.label' },
    { key: 'icon', type: 'icon', label: 'Icon', labelKey: 'widget.field.icon' },
  ],
  render(ctx) {
    const { root, refs } = createTile(ctx, { extraClass: 'hd-tile--chip' });
    root._refs = refs;
    this.update(root, ctx);
    return root;
  },
  update(root, ctx) {
    if (!root._refs) return;
    updateTile(root, root._refs, ctx);
    root.classList.toggle('is-on', isActive(ctx.state));
  },
};
