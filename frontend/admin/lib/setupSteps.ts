/**
 * The guided setup's steps, as data — shared by the guide itself
 * (components/SetupGuide.tsx) and Home, which mentions the ones left undone.
 *
 * The order is the server's (`STEP_IDS` in storage/setup_progress.py). The six
 * connections are steps of their own so each can be skipped on its own, and
 * share one entry in the step list ("Connections").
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
}

export type SetupGroupId = 'welcome' | 'ha' | 'rooms' | 'people' | 'have' | 'sources' | 'connections' | 'pictures' | 'screen' | 'done';

export const SETUP_GROUPS: { id: SetupGroupId; label: string }[] = [
  { id: 'welcome', get label() { return t('admin.guide.group.welcome'); } },
  { id: 'ha', get label() { return t('admin.guide.group.ha'); } },
  { id: 'rooms', get label() { return t('admin.guide.group.rooms'); } },
  { id: 'people', get label() { return t('admin.guide.group.people'); } },
  { id: 'have', get label() { return t('admin.guide.step.have'); } },
  { id: 'sources', get label() { return t('admin.guide.step.sources'); } },
  { id: 'connections', get label() { return t('admin.guide.group.connections'); } },
  { id: 'pictures', get label() { return t('admin.guide.group.pictures'); } },
  { id: 'screen', get label() { return t('admin.guide.group.screen'); } },
  { id: 'done', get label() { return t('admin.guide.group.done'); } },
];

export const SETUP_STEPS: SetupStep[] = [
  { id: 'welcome', get label() { return t('admin.guide.stepName.welcome'); }, group: 'welcome', optional: false, later: '#/settings/guide' },
  { id: 'ha', get label() { return t('admin.guide.stepName.ha'); }, group: 'ha', optional: false, later: '#/settings' },
  // Rooms come from Home Assistant's areas, people from its persons: not asked without it.
  { id: 'rooms', get label() { return t('admin.guide.stepName.rooms'); }, group: 'rooms', optional: true, later: '#/rooms', mode: 'full' },
  { id: 'people', get label() { return t('admin.guide.stepName.people'); }, group: 'people', optional: true, later: '#/people/accounts', mode: 'full' },
  { id: 'have', get label() { return t('admin.guide.step.have'); }, group: 'have', optional: true, later: '#/features' },
  { id: 'sources', get label() { return t('admin.guide.step.sources'); }, group: 'sources', optional: true, later: '#/settings/sources', mode: 'standalone' },
  { id: 'frigate', get label() { return t('admin.guide.stepName.frigate'); }, group: 'connections', optional: true, later: '#/settings', needs: 'cameras',
    get adds() { return t('admin.guide.adds.frigate'); } },
  { id: 'immich', get label() { return t('admin.guide.stepName.immich'); }, group: 'connections', optional: true, later: '#/settings', needs: 'photos',
    get adds() { return t('admin.guide.adds.immich'); } },
  { id: 'media', get label() { return t('admin.guide.stepName.media'); }, group: 'connections', optional: true, later: '#/settings', needs: 'plex',
    get adds() { return t('admin.guide.adds.media'); } },
  { id: 'music', get label() { return t('admin.guide.stepName.music'); }, group: 'connections', optional: true, later: '#/settings', needs: 'music',
    get adds() { return t('admin.guide.adds.music'); } },
  { id: 'mqtt', get label() { return t('admin.guide.stepName.mqtt'); }, group: 'connections', optional: true, later: '#/settings', needs: 'mqtt',
    get adds() { return t('admin.guide.adds.mqtt'); } },
  { id: 'mealie', get label() { return t('admin.guide.stepName.mealie'); }, group: 'connections', optional: true, later: '#/settings', needs: 'recipes',
    get adds() { return t('admin.guide.adds.mealie'); } },
  { id: 'pictures', get label() { return t('admin.guide.stepName.pictures'); }, group: 'pictures', optional: true, later: '#/design/pictures' },
  { id: 'screen', get label() { return t('admin.guide.stepName.screen'); }, group: 'screen', optional: true, later: '#/screens/add' },
  { id: 'done', get label() { return t('admin.guide.stepName.done'); }, group: 'done', optional: false, later: '#/settings/guide' },
];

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
