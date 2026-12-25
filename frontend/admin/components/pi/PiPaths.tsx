/**
 * Add a wall screen (Raspberry Pi): the Homeframe image first, then the
 * official-OS ways, one ending (ADMIN-UX-PLAN §16.3).
 *
 * - **The Homeframe image.** The Homeframe Imager file for this server's
 *   version (homeframe.rpi-imager-manifest): double-clicked, Raspberry Pi
 *   Imager 2.0+ opens with Homeframe in its OS list, and its customization
 *   (Wi-Fi, hostname, user) works. The same list is offered as an
 *   rpi-imager:// link and as the address for "Use custom URL". The bare
 *   .img.xz ("Use custom") stays as the advanced way: Imager then offers no
 *   settings, so the Pi needs a cable or the screen's own Wi-Fi setup. On its
 *   first boot the Pi finds this server on the network and shows a pairing
 *   code and a setup key; it appears under "Waiting to be set up", and Adopt
 *   asks for both.
 *
 * The official Raspberry Pi OS ways, closed under "Other ways":
 *
 * - **New Pi: Raspberry Pi Imager.** The card is written with Wi-Fi and a
 *   name, plus two first-boot lines in its `user-data` file. On its first
 *   boot the Pi installs the screen software from this server and shows a
 *   pairing code: it appears under "Waiting to be set up", and Adopt asks for
 *   the code on its screen. No SSH, no password typed here.
 * - **It already has Raspberry Pi OS.** The same thing as one line to paste
 *   on the Pi.
 * - **Adopt over SSH.** The guide that was here before (PiSetup): the address
 *   and the password once (never kept), this server's key left on the Pi.
 *
 * Both lines pin what they run: the one line checks the installer's SHA-256,
 * and the installer checks the bundle's (backend provision/bundle.py).
 */

import { Download } from 'lucide-react';
import { useEffect, useState } from 'react';

import { api, type OneLine } from '../../api';
import { On } from '../guide/GuideStep';
import { HelpLink } from '../help/HelpSheet';
import { PiSetup } from '../PiSetup';
import { ServerAddress } from '../screen/ServerAddress';
import {
  CodePicture, DeviceTiers, ImageDownload, ImagerPicture, imagerLink, imageUrl, IMAGE_FILES, IMAGER_FILES, OtherWays, StepPictures,
} from '../screen/DeviceImage';
import { Section } from '../Shell';
import { Note, Segmented } from '../ui/ad';
import { Copyable } from '../ui/Copyable';
import { t } from '../../../src/core/i18n.js';
import { inline } from '../../lib/inline';

export type PiPath = 'imager' | 'line' | 'ssh';

/** The three ways, each with the catalog id of its label. */
const PATHS: Array<{ value: PiPath; label: string }> = [
  { value: 'imager', label: 'admin.pi.paths.path.imager' },
  { value: 'line', label: 'admin.pi.paths.path.line' },
  { value: 'ssh', label: 'admin.pi.paths.path.ssh' },
];

export function useOneLine(): { line: OneLine | null; error: string | null } {
  const [line, setLine] = useState<OneLine | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    api.piOneLine()
      .then((found) => { if (live) setLine(found); })
      .catch((cause: Error) => { if (live) setError(cause.message); });
    return () => { live = false; };
  }, []);
  return { line, error };
}

export function PiPaths({ found }: { found?: { name: string; round: number } }) {
  const { line, error } = useOneLine();
  return (
    <div className="hda-stack min-w-0 max-w-(--measure)">
      {/* A Pi found on the network already runs an OS: it starts on the other ways, at SSH. */}
      {found ? null : <PiImagePath version={line?.release} />}
      <OtherWays title={t('admin.pi.paths.otherWays')} open={Boolean(found)}>
        <OfficialPaths found={found} line={line} error={error} />
      </OtherWays>
      <DeviceTiers />
    </div>
  );
}

/** The Homeframe image, written with Raspberry Pi Imager from Homeframe's own list. */
function PiImagePath({ version }: { version?: string }) {
  const manifest = imageUrl(version, IMAGER_FILES.manifest);
  const list = imageUrl(version, IMAGER_FILES.list);
  return (
    <div className="hda-stack" data-path="image">
      <h3 className="hda-h3">{t('admin.pi.paths.image.title')}</h3>
      <a className="hda-btn hda-btn--primary hda-btn--wrap self-start" href={manifest} download>
        <Download aria-hidden="true" size={16} />
        {t('admin.pi.paths.image.download')}
      </a>
      <p className="m-0 hda-dim text-sm [overflow-wrap:anywhere]">
        {version
          ? t('admin.pi.paths.image.fileNoteVersion', { file: IMAGER_FILES.manifest, version })
          : t('admin.pi.paths.image.fileNote', { file: IMAGER_FILES.manifest })}
      </p>
      <StepPictures>
        <ImagerPicture />
        <CodePicture />
      </StepPictures>
      <ol className="m-0 grid list-decimal gap-2xs ps-[1.4em] text-sm text-ink-2 [overflow-wrap:anywhere]">
        <li>{inline('admin.pi.paths.image.install', { imager: <On>Raspberry Pi Imager</On> })}</li>
        <li>{inline('admin.pi.paths.image.open', { homeframe: <On>Homeframe</On> })}</li>
        <li>{inline('admin.pi.paths.image.pick', { device: <On>{t('admin.pi.paths.menu.device')}</On>, os: <On>{t('admin.pi.paths.menu.os')}</On>, homeframe: <On>Homeframe</On>, storage: <On>{t('admin.pi.paths.menu.storage')}</On> })}</li>
        <li>{inline('admin.pi.paths.customize', { hostname: <On>{t('admin.pi.paths.menu.hostname')}</On>, userpass: <On>{t('admin.pi.paths.menu.userpass')}</On>, wifi: <On>{t('admin.pi.paths.menu.wifi')}</On>, timezone: <On>{t('admin.pi.paths.menu.timezone')}</On> })}</li>
        <li>{t('admin.pi.paths.image.write')}</li>
        <li>{inline('admin.pi.paths.image.appears', { waiting: <On>{t('admin.pi.paths.menu.waiting')}</On>, adopt: <On>{t('admin.pi.paths.menu.adopt')}</On> })}</li>
      </ol>
      <p className="m-0 hda-dim text-sm">{t('admin.pi.paths.image.noNetwork')}</p>
      <p className="m-0 hda-dim text-sm"><ServerAddress /></p>
      <OtherWays title={t('admin.pi.paths.image.fileFails')}>
        <p className="m-0 text-sm">
          {inline('admin.pi.paths.image.link', { link: <a href={imagerLink(list)}>{t('admin.pi.paths.image.linkText')}</a>, appOptions: <On>{t('admin.pi.paths.menu.appOptions')}</On>, repo: <On>{t('admin.pi.paths.menu.repo')}</On>, customUrl: <On>{t('admin.pi.paths.menu.customUrl')}</On> })}
        </p>
        <Copyable label={t('admin.pi.paths.image.listLabel')} text={list} rows={2} />
      </OtherWays>
      <OtherWays title={t('admin.pi.paths.image.advanced')}>
        <p className="m-0 text-sm">
          {inline('admin.pi.paths.image.advancedBody', { useCustom: <On>{t('admin.pi.paths.menu.useCustom')}</On> })}
        </p>
        <ImageDownload file={IMAGE_FILES.pi} version={version} size="1 GB" label={t('admin.pi.paths.image.downloadFile')} quiet />
      </OtherWays>
      <p className="m-0 hda-dim text-sm">
        {t('admin.pi.paths.image.updates')}{' '}
        <HelpLink article="raspberry-pi-imager">{t('admin.pi.paths.image.help')}</HelpLink>
      </p>
    </div>
  );
}

/** The ways that start from the official Raspberry Pi OS (unchanged). */
function OfficialPaths({ found, line, error }: { found?: { name: string; round: number }; line: OneLine | null; error: string | null }) {
  // A Pi found on the network already runs something and answers SSH.
  const [path, setPath] = useState<PiPath>(found ? 'ssh' : 'imager');
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname);
  const missing = error
    ? <Note tone="alert">{t('admin.pi.lineFailed', { error })}</Note>
    : null;
  return (
    <>
      <Segmented<PiPath> label={t('admin.pi.paths.official.how')} value={path} onChange={setPath} options={PATHS.map((p) => ({ ...p, label: t(p.label) }))} />
      {local && path !== 'ssh' ? (
        <Note tone="alert">
          {t('admin.pi.paths.official.local', { host: window.location.hostname })}
        </Note>
      ) : null}
      {path === 'imager' && (missing ?? <ImagerPath line={line} />)}
      {path === 'line' && (missing ?? <OneLinePath line={line} />)}
      {path === 'ssh' && (
        <>
          <p className="m-0 hda-dim text-sm">
            {t('admin.pi.paths.ssh.intro')}{' '}
            <HelpLink article="raspberry-pi-ssh">{t('admin.pi.paths.ssh.help')}</HelpLink>
          </p>
          <PiSetup key={found?.round ?? 0} found={found?.name} />
        </>
      )}
    </>
  );
}

function ImagerPath({ line }: { line: OneLine | null }) {
  return (
    <div className="hda-stack" data-path="imager">
      <ol className="m-0 grid list-decimal gap-2xs ps-[1.4em] text-sm text-ink-2 [overflow-wrap:anywhere]">
        <li>{inline('admin.pi.paths.imager.open', { imager: <On>Raspberry Pi Imager</On> })}</li>
        <li>
          {inline('admin.pi.paths.imager.pick', { device: <On>{t('admin.pi.paths.menu.device')}</On>, os: <On>{t('admin.pi.paths.menu.os')}</On>, other: <On>{t('admin.pi.paths.menu.piosOther')}</On>, lite: <On>{t('admin.pi.paths.menu.piosLite')}</On>, storage: <On>{t('admin.pi.paths.menu.storage')}</On> })}
        </li>
        <li>{inline('admin.pi.paths.customize', { hostname: <On>{t('admin.pi.paths.menu.hostname')}</On>, userpass: <On>{t('admin.pi.paths.menu.userpass')}</On>, wifi: <On>{t('admin.pi.paths.menu.wifi')}</On>, timezone: <On>{t('admin.pi.paths.menu.timezone')}</On> })}</li>
        <li>{inline('admin.pi.paths.imager.eject', { bootfs: <On>bootfs</On> })}</li>
        <li>
          {inline('admin.pi.paths.imager.edit', { userData: <On>user-data</On>, bootfs: <On>bootfs</On>, runcmd: <On>runcmd:</On> })}
        </li>
        <li>
          {t('admin.pi.paths.imager.first')}
        </li>
        <li>
          {inline('admin.pi.paths.imager.adopt', { waiting: <On>{t('admin.pi.paths.menu.waiting')}</On>, adopt: <On>{t('admin.pi.paths.menu.adopt')}</On> })}
        </li>
      </ol>
      {line
        ? <Copyable label={t('admin.pi.paths.imager.linesLabel')} text={line.first_boot} rows={6} />
        : <p className="hda-dim m-0" role="status">{t('admin.pi.paths.imager.gettingLines')}</p>}
      <p className="m-0 hda-dim text-sm">
        {inline('admin.pi.paths.imager.noUserData', { line: <On>{t('admin.pi.paths.path.line')}</On> })}{' '}
        <HelpLink article="raspberry-pi-imager">{t('admin.pi.paths.image.help')}</HelpLink>
      </p>
    </div>
  );
}

function OneLinePath({ line }: { line: OneLine | null }) {
  return (
    <div className="hda-stack" data-path="line">
      <p className="m-0">
        {t('admin.pi.paths.line.intro')}
      </p>
      {line
        ? <Copyable label={t('admin.pi.paths.line.label')} text={line.command} rows={3} hint={line.version ? t('admin.pi.paths.line.version', { version: line.version }) : undefined} />
        : <p className="hda-dim m-0" role="status">{t('admin.pi.paths.line.getting')}</p>}
      <p className="m-0 hda-dim text-sm">
        {inline('admin.pi.paths.line.note', { waiting: <On>{t('admin.pi.paths.menu.waiting')}</On> })}{' '}
        <HelpLink article="raspberry-pi-ssh">{t('admin.pi.paths.line.help')}</HelpLink>
      </p>
    </div>
  );
}

/** The Screens page's "Add a wall screen": the ways above, in one section. */
export function AddPi({ focus = false, prefill }: { focus?: boolean; prefill?: { address: string; name: string; round: number } }) {
  useEffect(() => {
    // Reached from the first-run guide's "First screen": land on it.
    if (focus) document.getElementById('pi-add')?.scrollIntoView?.({ block: 'start' });
  }, [focus]);
  return (
    <Section
      id="pi-add"
      title={t('admin.pi.paths.add.title')}
      hint={t('admin.pi.paths.add.hint')}
    >
      {/* A Pi found on the network has been flashed and switched on already:
          it starts on the SSH guide, at finding it, with its name filled in. */}
      <PiPaths found={prefill ? { name: prefill.name || prefill.address, round: prefill.round } : undefined} />
    </Section>
  );
}
