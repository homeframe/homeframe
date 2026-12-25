/**
 * The demo house's live TV channels (#310): what the server answers with Tunarr
 * connected (backend api/tunarr.py). The demo house has no Tunarr, so four
 * made-up channels run made-up programs back to back from the visitor's
 * midnight, so something is always on now and next. The TV app's demo has the
 * same channels (tv-app DemoHouse.kt `liveTv`). Putting one on a TV answers as
 * the server would, with nothing switched on. Three made-up antenna channels
 * (an HDHomeRun's, #314) come first in /api/live-tv/channels.
 */

/** Each channel: its name, and its programs as [title, episode title, minutes]. */
export const LIVE_CHANNELS = [
  ['Harbor Lights', [['The Lighthouse Keepers', 'The Long Tide', 30], ['The Lighthouse Keepers', 'Fog Warning', 30], ['Pocket Detectives', 'The Missing Mitten', 25]]],
  ['Saturday Matinee', [['The Paper Kite', '', 95], ['Moonlit Orchard', '', 110], ['Nine Bridges Over Fenwick', '', 120]]],
  ['Night Owl Theater', [["The Tinsmith's Lantern", '', 100], ['Last Tram to Wexmoor', '', 90]]],
  ['Comet TV', [['Maple Street Bakery', 'Rising Dough', 22], ['Maple Street Bakery', 'Second Helpings', 22], ["Captain Pip's Garden", 'Snail Mail', 11]]],
];

/** The antenna's channels (#314): number, name, network, and their programs as above. */
export const ANTENNA_CHANNELS = [
  ['2.1', 'KDEM', 'CBS', [['Evening News', '', 30], ['The Quiz Wall', '', 30], ['Harbor Patrol', 'Night Shift', 60]]],
  ['4.1', 'KHFM', 'NBC', [['Garden Hour', 'Winter Bulbs', 60], ['Kitchen Table', '', 30]]],
  ['9.1', 'KPUB', 'PBS', [['Wild Coasts', 'Tide Pools', 60], ['Science Corner', 'Ice', 30]]],
];

function onNow(shows, midnight, at) {
  let start = midnight;
  for (let k = 0; ; k += 1) {
    const show = shows[k % shows.length];
    const stop = start + show[2] * 60_000;
    if (stop > at) {
      const next = shows[(k + 1) % shows.length];
      return { now: program(show, start, stop, k), next: program(next, stop, stop + next[2] * 60_000, k + 1) };
    }
    start = stop;
  }
}

/** GET /api/live-tv/channels at `now` (a Date): the antenna's group, then Tunarr's. */
export function liveTvChannels(now) {
  const at = now.getTime();
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const antenna = ANTENNA_CHANNELS.map(([number, name, affiliate, shows]) => ({
    id: `antenna:${number}`, number, name, source: 'antenna', affiliate, hd: true, video: 'MPEG2', audio: 'AC3',
    ...onNow(shows, midnight, at),
  }));
  const tunarr = liveChannels(now);
  return {
    configured: true,
    groups: [
      { id: 'antenna', configured: true, channels: antenna, read_at: at / 1000, guide_at: at / 1000, error: '', guide_error: '', now: at },
      { id: 'tunarr', ...tunarr, channels: tunarr.channels.map((c) => ({ ...c, source: 'tunarr' })) },
    ],
    now: at,
  };
}

/** The tile the living room's board shows them on (backend api/window.py's `live_tv` candidate). */
export const LIVE_TILE = { key: 'live_tv', kind: 'live_tv', label: 'On TV now' };

function program([title, subtitle], start, stop, k) {
  return {
    kind: 'content', type: subtitle ? 'episode' : 'movie', title, subtitle, start, stop,
    ...(subtitle ? { season: 1, episode: (k % 12) + 1 } : {}),
  };
}

/** GET /api/tunarr/channels at `now` (a Date). */
export function liveChannels(now) {
  const at = now.getTime();
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const channels = LIVE_CHANNELS.map(([name, shows], index) => {
    let start = midnight;
    for (let k = 0; ; k += 1) {
      const show = shows[k % shows.length];
      const stop = start + show[2] * 60_000;
      if (stop > at) {
        const next = shows[(k + 1) % shows.length];
        return {
          id: `demo-${index + 1}`, number: index + 1, name, group: '',
          now: program(show, start, stop, k), next: program(next, stop, stop + next[2] * 60_000, k + 1),
        };
      }
      start = stop;
    }
  });
  return { configured: true, channels, read_at: at / 1000, error: '', now: at };
}

/** The living room's board with the On TV now tile, until a capture has it. */
export function withLiveTile(board) {
  if (board?.id !== 'livingroom-window') return board;
  for (const page of board.pages ?? []) {
    for (const widget of page.widgets ?? []) {
      if (widget.type !== 'window') continue;
      const tiles = widget.config.tiles ?? [];
      if (!tiles.some((tile) => tile.kind === 'live_tv')) widget.config.tiles = [...tiles, { ...LIVE_TILE }];
    }
  }
  return board;
}

/** POST /api/tunarr/watch: the chain's answer, as the server gives it, with nothing switched on. */
export function liveWatch(body, now) {
  const channel = liveTvChannels(now).groups.flatMap((g) => g.channels).find((c) => c.id === body?.channel);
  if (!channel) return { status: 404, body: { detail: 'That channel is not there any more' } };
  const target = String(body?.target ?? '');
  return { status: 200, body: { ok: true, steps: [
    { step: 'check', ok: true, detail: `${target}'s TV app is connected` },
    { step: 'play', ok: true, detail: `Asked ${target} to put on ${channel.name}` },
  ] } };
}
