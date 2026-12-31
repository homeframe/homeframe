/**
 * The ring's angle math (ring.js): where a point sits on a 270-degree dial.
 * On its own because a thermostat tile's dial (widgets/tier1/thermostat-dial.js)
 * reads it at start, and the ring itself loads with the detail screens (#327).
 */

/** Degrees of travel. The remaining 90 sit at the bottom as the dead zone. */
const SWEEP = 270;

/* Clockwise from twelve o'clock. 225 is the lower left; sweeping 270 from there
 * ends at 135, the lower right — so the 90-degree gap is centered on six. */
const START = 225;

/**
 * Where a point sits on the dial, or null if it is in the dead zone.
 *
 * Exported because the angle math is the part that is easy to get subtly
 * wrong — mirrored, or rotated a quarter turn — and it is far cheaper to test
 * directly than through a synthesized drag.
 */
export function angleToFraction(dx, dy) {
  // Screen coordinates put +y downwards, so this is atan2(x, -y) to measure
  // clockwise from 12 o'clock rather than anticlockwise from 3.
  let degrees = (Math.atan2(dx, -dy) * 180) / Math.PI;
  if (degrees < 0) degrees += 360;

  const travelled = (degrees - START + 360) % 360;
  if (travelled > SWEEP) return null;
  return travelled / SWEEP;
}
