/**
 * Settings → Connections, by dependency (ADMIN-UX-PLAN §16.2): what the
 * features that are on rely on, or what is set up, each with its state, the
 * features it serves and where it is set up: a form on this page, another
 * admin page (a screen is added from Screens, a calendar link from Calendars
 * & weather), Home Assistant, or the device or network itself. A connection
 * nothing needs and nobody set up is left out (#332), and so is one only a
 * feature's optional need names (Kroger for Lists): those wait under "More
 * connections" with the forms nobody uses.
 */

import type { DependencyState as DepState, FeatureCatalog, FeatureInfo } from '../../api/features';
import { goTo } from '../../lib/utils';
import { statusMessage } from '../../lib/statusWords';
import { HelpLink } from '../help/HelpSheet';
import { Section } from '../Shell';
import { Button, Empty } from '../ui/ad';
import { CONNECTION_FOR } from './connectionFor';
import { DependencyState } from './DependencyBadge';
import { depName, featureNames } from './names';
import { useFeatures } from './useFeatures';
import { formatList, t } from '../../../src/core/i18n.js';

type DepUse = Pick<DepState, 'id' | 'state' | 'used_by' | 'required_by'>;

function setUp(dep: Pick<DepState, 'state'>): boolean {
  return dep.state === 'working' || dep.state === 'configured' || dep.state === 'not_working';
}

/** Only better-with: every feature that is on and uses it lists it as an
 * optional need (Kroger for Lists). The server says which features need it
 * (`required_by`); from one that does not, the features' needs say, and a
 * feature the catalog does not list counts as needing it, so nothing is folded
 * away on a guess. */
export function optionalOnly(dep: DepUse, features: readonly FeatureInfo[] = []): boolean {
  const usedBy = dep.used_by ?? [];
  if (!usedBy.length) return false;
  if (dep.required_by) return dep.required_by.length === 0;
  return usedBy.every((id) => {
    const needs = features.find((feature) => feature.id === id)?.needs.filter((need) => need.ids.includes(dep.id));
    return !!needs?.length && needs.every((need) => !need.required);
  });
}

/** Set up or needed: a connection somebody relies on, or that is waiting on
 * them. One only a feature's optional need names, that nobody set up, is not
 * (#332): it waits under "More connections" instead of "Not set up" on every
 * house. */
export function depInUse(dep: DepUse, features?: readonly FeatureInfo[]): boolean {
  return setUp(dep) || ((dep.used_by?.length ?? 0) > 0 && !optionalOnly(dep, features));
}

/** Not set up, and only an optional need of a feature that is on names it. */
export function optionalConnections(catalog: FeatureCatalog | null): DepState[] {
  if (!catalog) return [];
  return catalog.dependencies
    .filter((dep) => !dep.core && !setUp(dep) && optionalOnly(dep, catalog.features))
    .sort((a, b) => depName(a).localeCompare(depName(b)));
}

/** Another admin page where it is set up: Homeframe's own sources, a screen, the network. */
const ADMIN_PAGE: Record<string, string> = {
  calendar_links: '#/settings/sources', calendar_accounts: '#/settings/sources',
  open_meteo: '#/settings/sources', weather_services: '#/settings/sources', homeframe_lists: '#/settings/sources',
  raspberry_pi: '#/screens/add/pi', android_tablet: '#/screens/add', android_tv: '#/screens/add',
  eink_device: '#/screens/add', esp_touch_panel: '#/screens/add', samsung_frame_tv: '#/design/pictures',
  trusted_network: '#/settings/network', reverse_proxy: '#/settings/network', forward_auth: '#/settings/network',
};

/** Kinds Home Assistant holds, and the devices it is where they are set up. */
const IN_HA_KINDS = new Set(['homeassistant', 'ha_integration', 'sensor_role']);
const IN_HA_IDS = new Set(['smart_plug', 'ble_proxies', 'voice_pipeline']);

export type DepWhere = { href: string } | { words: string } | null;

/** Where a dependency with no form on this page is set up. Never "In Home
 * Assistant" for a Raspberry Pi or a tablet (#332): a screen is added from
 * Screens, a device's own setting is on the device. */
export function whereSetUp(dep: Pick<DepState, 'id' | 'kind'>): DepWhere {
  const page = ADMIN_PAGE[dep.id];
  if (page) return { href: page };
  if (IN_HA_KINDS.has(dep.kind) || IN_HA_IDS.has(dep.id)) return { words: t('admin.connections.where.ha') };
  if (dep.kind === 'hardware' || dep.kind === 'device_app') return { words: t('admin.connections.where.device') };
  if (dep.kind === 'network') return { words: t('admin.connections.where.network') };
  // A service with no form here (go2rtc, Frigate+): its article says where.
  return null;
}

/** The most names a "Used by" line says before "and N more". */
const SHOWN = 4;

/** "A, B and C" the locale's way ("A وB" in Arabic, "A und B" in German); past
 * four names, "A, B, C, D and 2 more", the "and" the language's own too. */
export function usedByList(names: string[]): string {
  if (names.length <= SHOWN + 1) return formatList(names);
  return formatList([...names.slice(0, SHOWN), t('admin.connections.andMore', { count: names.length - SHOWN })]);
}

/** One dependency: its state, the features that use it, where it is set up. */
export function DepRow({ dep, names, optional = false }: {
  dep: DepState; names: ReadonlyMap<string, string>;
  /** Under "More connections": only a feature's optional need names it. */
  optional?: boolean;
}) {
  const form = CONNECTION_FOR[dep.id];
  const usedBy = (dep.used_by ?? []).map((id) => names.get(id) ?? id);
  const where = form ? null : whereSetUp(dep);
  const label = dep.state === 'working' ? t('admin.connections.open') : t('admin.connections.setUp');
  return (
    <li className="hda-dep">
      <div className="hda-dep__lead">
        <strong>{depName(dep)}</strong>
        <DependencyState dep={dep} />
      </div>
      <p className="hda-dep__used">
        {optional && usedBy.length
          ? t('admin.connections.optionalFor', { names: usedByList(usedBy) })
          : usedBy.length
          ? t('admin.connections.usedBy', { names: usedByList(usedBy) })
          : t('admin.connections.usedByNone')}
        {dep.message ? ` ${statusMessage(dep)}` : ''}
      </p>
      <div className="hda-dep__act">
        {form ? (
          <Button size="sm" onClick={() => goTo(form.section)}>{label}</Button>
        ) : where && 'href' in where ? (
          <a className="hda-btn hda-btn--sm" href={where.href}>{label}</a>
        ) : where ? (
          <span className="hda-dep__where">{where.words}</span>
        ) : null}
        {dep.help ? <HelpLink article={dep.help}>{t('admin.connections.how')}</HelpLink> : null}
      </div>
    </li>
  );
}

export function ConnectionsOverview() {
  const catalog = useFeatures();
  if (!catalog) return null;
  const names = featureNames(catalog.features);
  // What is in use (a feature that is on relies on it, or it is set up); worst first.
  const rank = { not_working: 0, found: 1, missing: 2, configured: 3, working: 4 } as const;
  const shown = catalog.dependencies
    .filter((dep) => !dep.core && depInUse(dep, catalog.features))
    .sort((a, b) => rank[a.state] - rank[b.state] || depName(a).localeCompare(depName(b)));
  const item = (dep: DepState) => <DepRow key={dep.id} dep={dep} names={names} />;
  const working = shown.filter((dep) => dep.state === 'working');
  const todo = shown.filter((dep) => dep.state !== 'working');
  return (
    <Section
      id="connections-overview"
      title={t('admin.connections.overview.title')}
      hint={t('admin.connections.overview.hint')}
    >
      {shown.length === 0 ? <Empty nothingToDo>{t('admin.connections.overview.none')}</Empty> : (
        <>
          {todo.length ? <ul className="hda-deps">{todo.map(item)}</ul> : null}
          {/* What works is folded (#332): on a house with most features on the
              list was mostly "Working", and what needs a hand was lost in it. */}
          {working.length ? (
            <details className="hda-disclosure" data-working-connections="">
              <summary>{t('admin.connections.working', { count: working.length })}</summary>
              <ul className="hda-deps mt-sm">{working.map(item)}</ul>
            </details>
          ) : null}
        </>
      )}
    </Section>
  );
}
