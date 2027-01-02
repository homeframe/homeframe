/**
 * The settings screens, addressed one at a time.
 *
 * Each section is its own file; this is only the switch between them. The
 * grouping follows `Shell.tsx`'s SECTIONS — the way somebody arriving with a
 * problem would look, not the way the code is organized.
 */

import type { DashboardSummary } from '../api';
import { CalendarFeed } from './CalendarFeed';
import { ConnectionsPage } from './connections/ConnectionsPage';
import { CoverLimits } from './CoverLimits';
import { HeatingSchedule } from './HeatingSchedule';
import { Groups } from './Groups';
import { Home } from './Home';
import { Features } from './features/Features';
import { FeatureGate } from './features/FeatureGate';
import { DependencyBadge } from './features/DependencyBadge';
import { SECTIONS } from './Shell';
import { HouseAppearance } from './HouseAppearance';
import { ThemeGallery } from './themes/ThemeGallery';
import { Integrations } from './Integrations';
import { FocusSection } from './FocusSection';
import { People } from './People';
import { Pets } from './people/Pets';
import { Pictures } from './Pictures';
import { Messages, TvApp } from './Screens';
import { MessageHistory, SendMessage } from './PersonMessages';
import { SendPhoto } from './SendPhoto';
import { ScreenSoftware } from './ScreenSoftware';
import { YouTubeSearch } from './media/YouTubeSearch';
import { Rooms } from './Rooms';
import { Screens } from './Screens';
import { Screensavers } from './Screensavers';
import { Users } from './Users';
import { StandaloneSources } from './standalone/Sources';
import { UnlockCard } from './standalone/UnlockCard';
import type { ComponentProps } from 'react';

import { lazyPage } from '../lib/lazyPage';
import { CHORES_READS, NETWORK_READS, ReadTogether, SETTINGS_READS, SYSTEM_READS } from '../api/bundles';

// The pages a person goes to for one errand, each loaded on demand
// (lib/lazyPage.tsx): the first load carries the sections' everyday pages only.
const AirQuality = lazyPage(() => import('./AirQuality').then((m) => m.AirQuality), /^\/settings\/sources(\/|$)/);
const Alerts = lazyPage(() => import('./Alerts').then((m) => m.Alerts), /^\/automations\/?$/);
const Chores = lazyPage(() => import('./Chores').then((m) => m.Chores), /^\/household\/chores(\/|$)/);
const HouseRecords = lazyPage(() => import('./HouseRecords').then((m) => m.HouseRecords), /^\/household\/records(\/|$)/);
const Moments = lazyPage(() => import('./Moments').then((m) => m.Moments), /^\/automations\/moments(\/|$)/);
const MorningBrief = lazyPage(() => import('./brief/MorningBrief').then((m) => m.MorningBrief), /^\/household\/brief(\/|$)/);
const MusicMode = lazyPage(() => import('./MusicMode').then((m) => m.MusicMode), /^\/household\/music(\/|$)/);
const Packages = lazyPage(() => import('./Packages').then((m) => m.Packages), /^\/household\/packages(\/|$)/);
const Permissions = lazyPage(() => import('./Permissions').then((m) => m.Permissions), /^\/people\/permissions(\/|$)/);
const Rules = lazyPage(() => import('./Rules').then((m) => m.Rules), /^\/automations\/rules(\/|$)/);
const Sports = lazyPage(() => import('./Sports').then((m) => m.Sports), /^\/household\/sports(\/|$)/);
const Energy = lazyPage(() => import('./Energy').then((m) => m.Energy), /^\/household\/energy(\/|$)/);
const Seasons = lazyPage(() => import('./Seasons').then((m) => m.Seasons), /^\/household\/seasons(\/|$)/);
const ThemeEditor = lazyPage(() => import('./themes/ThemeEditor').then((m) => m.ThemeEditor), /^\/design\/themes\/edit\//);
const Where = lazyPage(() => import('./Where').then((m) => m.Where), /^\/people\/where(\/|$)/);

// Pages most visits never open (December 2026: off the first load, 1.2 MB of
// script before): a settings tab for one job, the design gallery's own pages,
// a household tool. Fetched on intent like the others.
const Account = lazyPage(() => import('./Account').then((m) => m.Account), /^\/account(\/|$)/);
const Alarms = lazyPage(() => import('./Alarms').then((m) => m.Alarms), /^\/household\/alarms(\/|$)/);
const Countdowns = lazyPage(() => import('./standalone/Countdowns').then((m) => m.Countdowns), /^\/household\/countdowns(\/|$)/);
const TrashDay = lazyPage(() => import('./standalone/TrashDay').then((m) => m.TrashDay), /^\/household\/trash(\/|$)/);
const HomeMeals = lazyPage(() => import('./HomeMeals').then((m) => m.HomeMeals), /^\/household\/meals(\/|$)/);
const InboxPage = lazyPage(() => import('./inbox/InboxPage').then((m) => m.InboxPage), /^\/household\/inbox(\/|$)/);
const Templates = lazyPage(() => import('./templates/Templates').then((m) => m.Templates), /^\/design\/templates(\/|$)/);
const CommunityGallery = lazyPage(() => import('./gallery/CommunityGallery').then((m) => m.CommunityGallery), /^\/design\/gallery(\/|$)/);
const CustomTiles = lazyPage(() => import('./tiles/CustomTiles').then((m) => m.CustomTiles), /^\/design\/tiles(\/|$)/);
const NETWORK = /^\/settings\/network(\/|$)/;
const NetworkAndSignIn = lazyPage(() => import('./Network').then((m) => m.NetworkAndSignIn), NETWORK);
const TvLink = lazyPage(() => import('./Network').then((m) => m.TvLink), NETWORK);
const OidcSignInSection = lazyPage(() => import('./OidcSignIn').then((m) => m.OidcSignInSection), NETWORK);
const ProxySignInSection = lazyPage(() => import('./ProxySignIn').then((m) => m.ProxySignInSection), NETWORK);
const PinLockoutSection = lazyPage(() => import('./PinLockout').then((m) => m.PinLockoutSection), NETWORK);
const BACKUP = /^\/settings\/backup(\/|$)/;
const Backup = lazyPage(() => import('./Backup').then((m) => m.Backup), BACKUP);
const DashboardTransfer = lazyPage(() => import('./Backup').then((m) => m.DashboardTransfer), BACKUP);
const BackupSchedule = lazyPage(() => import('./BackupSchedule').then((m) => m.BackupSchedule), BACKUP);
const SYSTEM = /^\/settings\/system(\/|$)/;
const UpdateCentre = lazyPage(() => import('./system/UpdateCentre').then((m) => m.UpdateCentre), SYSTEM);
const HouseholdReport = lazyPage(() => import('./system/HouseholdReport').then((m) => m.HouseholdReport), SYSTEM);
const ReportProblem = lazyPage(() => import('./system/ReportProblem').then((m) => m.ReportProblem), SYSTEM);
const RunSetupAgain = lazyPage(() => import('./SetupGuide').then((m) => m.RunSetupAgain), SYSTEM);
const About = lazyPage(() => import('./About').then((m) => m.About), SYSTEM);
const ADVANCED = /^\/settings\/advanced(\/|$)/;
const ApiAndAssistants = lazyPage(() => import('./automation/ApiAndAssistants').then((m) => m.ApiAndAssistants), ADVANCED);
const VoiceRealtime = lazyPage(() => import('./automation/VoiceRealtime').then((m) => m.VoiceRealtime), ADVANCED);
const Ignored = lazyPage(() => import('./Ignored').then((m) => m.Ignored), ADVANCED);
const Profiles = lazyPage<NonNullable<ComponentProps<typeof import('./Profiles')['Profiles']>>>(() => import('./Profiles').then((m) => m.Profiles), ADVANCED);
const AuditTrail = lazyPage(() => import('./Backup').then((m) => m.AuditTrail), ADVANCED);
const Activity = lazyPage(() => import('./Activity').then((m) => m.Activity), /^\/settings\/activity(\/|$)/);

// --- the screen ------------------------------------------------------------

/**
 * One section's page, chosen by the rail, and its tab, chosen by the strip
 * under the heading (both in the hash). Seven sections by what you manage —
 * screens, boards, pictures, rooms and people, automation, setup — each
 * owning that thing for every kind of screen.
 */
export function SettingsSection({
  section,
  tab,
  route,
  go,
  dashboards,
  onDashboardsChanged,
  onProfilesChanged,
}: {
  section: string;
  /** The section's tab ('' for its first). */
  tab: string;
  /** Everything after the section in the hash, for drill-downs (a TV's page). */
  route: string[];
  go: (path: string) => void;
  dashboards: DashboardSummary[];
  /** A restore or an import changed what exists; the list should be refetched. */
  onDashboardsChanged?: () => void;
  /** A device profile was added, changed or removed under Screens. */
  onProfilesChanged?: () => void;
}) {
  // The sections stack straight into the page's grid (`hda-page`): each one is a
  // heading, a hint and its controls, separated by a hairline — not a card.
  // A page whose feature is off says so, with the switch, instead of its controls.
  const gate = SECTIONS.find((entry) => entry.id === section)?.tabs?.find((entry) => entry.value === tab)?.feature;
  return gate ? <FeatureGate feature={gate}>{renderSection()}</FeatureGate> : renderSection();

  function renderSection() {
  switch (section) {
    case 'features':
      return <><UnlockCard /><Features focus={route[0]} /></>;
    case 'home':
      return <><Home /><UnlockCard /></>;
    case 'screens':
      return <Screens dashboards={dashboards} tab={tab} route={route} go={go} onProfilesChanged={onProfilesChanged} />;
    case 'rooms':
      // A room's blinds' travel limits are a fact about its hardware.
      // Light groups are rooms' business (#358), not people's. So is a
      // thermostat's weekly schedule (#398).
      return <><Rooms focus={route[0]} drawer={route[1]} template={route[2]} /><Groups /><CoverLimits /><HeatingSchedule /></>;
    case 'people':
      return tab === 'where' ? <><DependencyBadge feature="room_presence" /><Where /></>
        : tab === 'accounts' ? <Users dashboards={dashboards} />
        : tab === 'permissions' ? <><Permissions dashboards={dashboards} /><FocusSection id={route[1]} /></>
        : <><People /><Pets /><CalendarFeed /></>;
    case 'design':
      // The Boards list itself is App's (it opens the editor); these are the rest.
      if (tab === 'themes') {
        return route[1] === 'edit' && route[2]
          ? <ThemeEditor key={route[2]} id={route[2]} compare={route[3] === 'compare'} dashboards={dashboards} go={go} />
          : <ThemeGallery dashboards={dashboards} go={go} />;
      }
      return tab === 'templates' ? <Templates route={route} go={go} />
        : tab === 'gallery' ? <CommunityGallery route={route} go={go} />
        : tab === 'tiles' ? <CustomTiles />
        : tab === 'look' ? <><HouseAppearance part="look" /><FocusSection id={route[1]} /></>
        : tab === 'night' ? <><HouseAppearance part="night" /><FocusSection id={route[1]} /></>
        : tab === 'pictures' ? <><Pictures /><FocusSection id={route[1]} /></>
        : tab === 'screensavers' ? <Screensavers />
        : null;
    case 'household':
      return tab === 'inbox' ? <InboxPage />
        : tab === 'brief' ? <MorningBrief route={route} go={go} />
        : tab === 'music' ? <><DependencyBadge feature="music_mode" /><MusicMode /></>
        : tab === 'alarms' ? <Alarms />
        : tab === 'chores' ? <><ReadTogether key="chores" paths={CHORES_READS} /><Chores /></>
        : tab === 'countdowns' ? <Countdowns />
        : tab === 'trash' ? <TrashDay />
        : tab === 'meals' ? <HomeMeals />
        : tab === 'records' ? <HouseRecords />
        : tab === 'sports' ? <Sports />
        : tab === 'packages' ? <><DependencyBadge feature="packages" /><Packages /></>
        : tab === 'energy' ? <Energy />
        : tab === 'seasons' ? <><DependencyBadge feature="seasons" /><Seasons /></>
        : <><SendMessage /><SendPhoto /><Messages /></>;
    case 'automations':
      // Rules react to the house; alerts describe it. Both answer "what should
      // a screen do on its own".
      return tab === 'rules' ? <><DependencyBadge feature="rules" /><Rules dashboards={dashboards} /></>
        : tab === 'moments' ? <><Moments /><FocusSection id={route[1]} /></>
        : <Alerts />;
    case 'settings':
      if (tab === 'sources') return <><StandaloneSources /><AirQuality /><FocusSection id={route[1]} /></>;
      if (tab === 'network') return <><ReadTogether key="network" paths={NETWORK_READS} /><NetworkAndSignIn /><OidcSignInSection /><ProxySignInSection /><PinLockoutSection /><TvLink /></>;
      if (tab === 'backup') {
        return (
          <>
            <Backup onRestored={onDashboardsChanged} />
            <BackupSchedule />
            <DashboardTransfer dashboards={dashboards} onImported={onDashboardsChanged} />
          </>
        );
      }
      if (tab === 'language') return <><HouseAppearance part="language" /><FocusSection id={route[1]} /></>;
      if (tab === 'system') return <><ReadTogether key="system" paths={SYSTEM_READS} /><UpdateCentre /><RunSetupAgain /><ScreenSoftware /><TvApp /><HouseholdReport /><ReportProblem /><About /></>;
      if (tab === 'activity') return <><Activity /><MessageHistory /></>;
      if (tab === 'advanced') {
        // What a household does not need day to day: kept, folded out of the way.
        return <><ApiAndAssistants /><VoiceRealtime /><Ignored /><Profiles onChanged={onProfilesChanged} /><AuditTrail /></>;
      }
      // What Homeframe connects to, and below it what each service reports (#358: one page, not two).
      return <><ReadTogether key="settings" paths={SETTINGS_READS} /><ConnectionsPage focus={route[0]} /><Integrations /><YouTubeSearch /></>;
    case 'account':
      return <Account />;
    default:
      return null;
  }
  }
}
