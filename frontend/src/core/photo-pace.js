/**
 * How much longer than the usual pace a screen's first photo change waits, in
 * ms (the admin's "Change its photos later by", #412). Every change after it
 * keeps the pace, so screens side by side stay apart. An offset past the pace
 * only says where in it to stand: 45 s at one photo every 30 is 15 s, in step
 * with the other screens all the same, and no photo is held for an hour.
 */
export function leadMs(offsetSeconds, intervalMs) {
  const offset = Number(offsetSeconds) * 1000;
  return offset > 0 && intervalMs > 0 ? offset % intervalMs : 0;
}
