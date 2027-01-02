/**
 * The guided setup's steps, as data — shared by the guide itself
 * (components/SetupGuide.tsx) and Home, which mentions the ones left undone.
 *
 * The order is the server's (`STEP_IDS` in storage/setup_progress.py): first
 * the few that end with the new screen reacting (release review, Dec 29) —
 * Welcome, Home Assistant or not, one room, the screen, its ready-made board,
 * a try, Done — then the rest, `extra`: asked for after Done ("More, when you
 * want it") or from the room step ("Connect my systems now"). The six
 * connections are steps of their own so each can be skipped on its own.
 */

import type { SetupProgress, SetupStepId } from '../api';
import { t } from '../../src/core/i18n.js';

export interface SetupStep {
  id: SetupStepId;
  label: string;
  /** The entry in the step list this step sits under. */
  group: SetupGroupId;
  /** Skip is offered. Home Assistant is the one step that is not optional. */
  optional: boolean;
  /** What it adds, in one line — the connections' reason to bother. */
  adds?: string;
  /** Where it is set up outside the guide, for "set up later". */
  later: string;
  /** A connection step asked only when this "What do you have?" answer is ticked. */
  needs?: string;
  /** Asked only in this mode: `standalone` (no Home Assistant) or `full` (docs/STANDALONE.md). */
  mode?: 'standalone' | 'full';
  /** After Done, when asked for: never on the way to the first screen. */
  extra?: boolean;
}

export type SetupGroupId = 'welcome' | 'ha' | 'room' | 'screen' | 'board' | 'try' | 'done' | 'more';

export const SETUP_GROUPS: { id: SetupGroupId; label: string }[] = [
  { id: 'welcome', get label() { return t('admin.guide.group.welcome'); } },
  { id: 'ha', get label() { return t('admin.guide.group.ha'); } },
  { id: 'room', get label() { return t('admin.guide.group.room'); } },
  { id: 'screen', get label() { return t('admin.guide.group.screen'); } },
  { id: 'board', get label() { return t('admin.guide.group.board'); } },
  { id: 'try', get label() { return t('admin.guide.group.try'); } },
  { id: 'done', get label() { return t('admin.guide.group.done'); } },
  { id: 'more', get label() { return t('admin.guide.group.more'); } },
];

/** A step list entry's name. */
export const setupGroupLabel = (id: SetupGroupId): string => SETUP_GROUPS.find((group) => group.id === id)?.label ?? '';

const more = { group: 'more' as const, optional: true, extra: true };

export const SETUP_STEPS: SetupStep[] = [
  { id: 'welcome', get label() { return t('admin.guide.stepName.welcome'); }, group: 'welcome', optional: false, later: '#/settings/guide' },
  { id: 'ha', get label() { return t('admin.guide.stepName.ha'); }, group: 'ha', optional: false, later: '#/settings' },
  { id: 'room', get label() { return t('admin.guide.stepName.room'); }, group: 'room', optional: false, later: '#/rooms' },
  { id: 'screen', get label() { return t('admin.guide.stepName.screen'); }, group: 'screen', optional: true, later: '#/screens/add' },
  { id: 'board', get label() { return t('admin.guide.stepName.board'); }, group: 'board', optional: true, later: '#/rooms' },
  { id: 'try', get label() { return t('admin.guide.stepName.try'); }, group: 'try', optional: true, later: '#/automations/moments' },
  { id: 'done', get label() { return t('admin.guide.stepName.done'); }, group: 'done', optional: false, later: '#/settings/guide' },
  // Rooms come from Home Assistant's areas, people from its persons: not asked without it.
  { id: 'rooms', get label() { return t('admin.guide.stepName.rooms'); }, ...more, later: '#/rooms', mode: 'full' },
  { id: 'people', get label() { return t('admin.guide.stepName.people'); }, ...more, later: '#/people/accounts', mode: 'full' },
  { id: 'have', get label() { return t('admin.guide.step.have'); }, ...more, later: '#/features' },
  { id: 'sources', get label() { return t('admin.guide.step.sources'); }, ...more, later: '#/settings/sources', mode: 'standalone' },
  { id: 'frigate', get label() { return t('admin.guide.stepName.frigate'); }, ...more, later: '#/settings', needs: 'cameras',
    get adds() { return t('admin.guide.adds.frigate'); } },
  { id: 'immich', get label() { return t('admin.guide.stepName.immich'); }, ...more, later: '#/settings', needs: 'photos',
    get adds() { return t('admin.guide.adds.immich'); } },
  { id: 'media', get label() { return t('admin.guide.stepName.media'); }, ...more, later: '#/settings', needs: 'plex',
    get adds() { return t('admin.guide.adds.media'); } },
  { id: 'media_server', get label() { return t('admin.guide.stepName.media_server'); }, ...more, later: '#/settings', needs: 'media_server',
    get adds() { return t('admin.guide.adds.media_server'); } },
  { id: 'music', get label() { return t('admin.guide.stepName.music'); }, ...more, later: '#/settings', needs: 'music',
    get adds() { return t('admin.guide.adds.music'); } },
  { id: 'mqtt', get label() { return t('admin.guide.stepName.mqtt'); }, ...more, later: '#/settings', needs: 'mqtt',
    get adds() { return t('admin.guide.adds.mqtt'); } },
  { id: 'mealie', get label() { return t('admin.guide.stepName.mealie'); }, ...more, later: '#/settings', needs: 'recipes',
    get adds() { return t('admin.guide.adds.mealie'); } },
  { id: 'pictures', get label() { return t('admin.guide.stepName.pictures'); }, ...more, later: '#/design/pictures' },
];

/** The connection steps: each one Connections page section, under "What do you have?". */
export const CONNECTION_STEPS = new Set<SetupStepId>(['frigate', 'immich', 'media', 'media_server', 'music', 'mqtt', 'mealie']);

export function setupStep(id: SetupStepId): SetupStep {
  return SETUP_STEPS.find((step) => step.id === id) ?? SETUP_STEPS[0]!;
}

/**
 * Whether the guide asks this step, given the steps the "What do you have?"
 * answers ask for (the server's `steps`; null before they were given, when
 * every step is asked).
 */
export function asked(step: SetupStep, steps: Set<string> | null, standalone = false): boolean {
  if (step.mode && step.mode !== (standalone ? 'standalone' : 'full')) return false;
  return !step.needs || steps === null || steps.has(step.id);
}

/** The optional steps somebody chose to skip, in the guide's order. */
export function skippedSteps(progress: SetupProgress): SetupStep[] {
  return SETUP_STEPS.filter((step) => step.optional && progress.steps[step.id]?.state === 'skipped');
}
