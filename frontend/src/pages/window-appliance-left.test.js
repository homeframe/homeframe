// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { _resetSurfaceManager } from '../core/surface-manager.js';

/* A running dryer on the board's clock, at rest too (#307): "Dryer 14 min". */

beforeEach(() => _resetSurfaceManager());
const mounted = [];
afterEach(() => {
  for (const root of mounted.splice(0)) {
    root._face?.destroy();
    root.remove();
  }
});

async function mount(states) {
  const { default: widget } = await import('./window.js');
  const tiles = [{ kind: 'appliance', entity: 'sensor.dryer_status', ends_entity: 'sensor.dryer_ends', label: 'Dryer' }];
  const root = widget.render({ states, config: { tiles }, dashboard: { id: 'laundry' }, api: {}, callService: () => {} });
  document.body.append(root);
  mounted.push(root);
  return root;
}

const lines = (root) => [...root.querySelectorAll('.hd-win__lines .hd-win__line')].map((l) => l.textContent);

describe('the clock says how long the dryer has left', () => {
  it('while it runs, from the finish time its device says', async () => {
    const ends = new Date(Date.now() + 14 * 60_000 - 2_000).toISOString();
    const root = await mount({
      'sensor.dryer_status': { state: 'running', last_changed: new Date().toISOString(), attributes: { device_class: 'enum' } },
      'sensor.dryer_ends': { state: ends, attributes: { device_class: 'timestamp' } },
    });
    await vi.waitFor(() => expect(lines(root)).toContain('Dryer 14 min'));
  });

  it('not once it has finished', async () => {
    const root = await mount({
      'sensor.dryer_status': { state: 'finished', last_changed: new Date().toISOString(), attributes: { device_class: 'enum' } },
      'sensor.dryer_ends': { state: new Date(Date.now() + 60_000).toISOString(), attributes: { device_class: 'timestamp' } },
    });
    await new Promise((resolve) => { setTimeout(resolve, 50); });
    expect(lines(root).join(' ')).not.toContain('Dryer');
  });
});
