import { useEffect, useState } from 'react';

import { api, ApiError } from '../../api';
import type { DiscoveredHa, HaTestResult } from '../../api';
import { StatusLine, useAction } from '../action';
import { Section } from '../Shell';
import { Button, ChipButton, Field, Input } from '../ui/ad';
import { formatList, t } from '../../../src/core/i18n.js';
import { ActionRow, StateChip, forget, usePending, type ConnectionState } from './shared';

// --- Home Assistant --------------------------------------------------------

/**
 * A failed test, said in words somebody setting this up for the first time
 * can act on. The server names the kind of failure; the exception text behind
 * it ("[Errno 111] Connect call failed") is for the logs, not for this line.
 */
export function haProblem(result: Pick<HaTestResult, 'reason'>): string {
  switch (result.reason) {
    case 'invalid_url':
      return t('admin.homeAssistant.problem.invalidUrl');
    case 'not_ha':
      return t('admin.homeAssistant.problem.notHa');
    case 'unreachable':
      return t('admin.homeAssistant.problem.unreachable');
    case 'timeout':
      return t('admin.homeAssistant.problem.timeout');
    case 'ssl':
      return t('admin.homeAssistant.problem.ssl');
    case 'auth':
      return t('admin.homeAssistant.problem.auth');
    default:
      return t('admin.homeAssistant.problem.other');
  }
}

/** "Home Assistant 2026.8.1": the product's name (a catalog's), then its version. */
function haVersion(version?: string | null): string {
  return `${t('admin.depName.home_assistant')} ${version ?? ''}`.trim();
}

/** "Home Assistant 2026.8.1 with 14 areas and 2 people": what a passing test found, listed the language's way. */
export function haFound(result: HaTestResult): string {
  const counts = [
    result.areas === undefined ? null : t('admin.homeAssistant.found.areas', { count: result.areas }),
    result.people === undefined ? null : t('admin.homeAssistant.found.people', { count: result.people }),
  ].filter((count): count is string => Boolean(count));
  const version = haVersion(result.ha_version);
  return counts.length ? t('admin.homeAssistant.found.with', { version, counts: formatList(counts) }) : version;
}

/** What a sign-in that came back (`/admin?ha=…`) says, in words. */
export function signInOutcome(code: string): { tone: 'ok' | 'error'; message: string } | null {
  switch (code) {
    case '': return null;
    case 'signed-in': return { tone: 'ok', message: t('admin.homeAssistant.signIn.done') };
    case 'expired': return { tone: 'error', message: t('admin.homeAssistant.signIn.expired') };
    case 'refused': return { tone: 'error', message: t('admin.homeAssistant.signIn.refused') };
    case 'not_admin': return { tone: 'error', message: t('admin.homeAssistant.signIn.notAdmin') };
    default: return { tone: 'error', message: haProblem({ reason: code as HaTestResult['reason'] }) };
  }
}

/** The outcome of a sign-in, read once from the address and then taken out of it. */
function takeSignInOutcome(): string {
  const params = new URLSearchParams(window.location.search);
  const code = params.get('ha') ?? '';
  if (code) {
    params.delete('ha');
    const rest = params.toString();
    window.history.replaceState(null, '', `${window.location.pathname}${rest ? `?${rest}` : ''}${window.location.hash}`);
  }
  return code;
}

/**
 * `onSaved` is for the guided setup, which waits on a saved, working
 * connection before it lets anybody past this step; `back` is where Home
 * Assistant's sign-in returns to.
 */
export function HomeAssistant({ onSaved, back = 'settings', tokenHelp }: {
  onSaved?: () => void;
  back?: 'guide' | 'settings';
  /** How to make a token, shown inside the token option only (the guide's steps). */
  tokenHelp?: React.ReactNode;
} = {}) {
  const [outcome] = useState(takeSignInOutcome);
  const [viaOAuth, setViaOAuth] = useState(false);
  const [useToken, setUseToken] = useState(false);
  const [baseUrl, setBaseUrl] = useState('');
  const [token, setToken] = useState('');
  const [configured, setConfigured] = useState<{ base_url: string | null } | null>(null);
  const [viaAddon, setViaAddon] = useState(false);
  const [connected, setConnected] = useState(false);
  const [version, setVersion] = useState<string | null>(null);
  const [found, setFound] = useState<DiscoveredHa[] | null>(null);
  // The address+token pair that last passed a test. Save is enabled only while
  // the fields still hold it: edit either and the evidence is stale.
  const [tested, setTested] = useState<{ baseUrl: string; token: string } | null>(null);
  const { status, run } = useAction();
  const { pending, track } = usePending<'discover' | 'signin' | 'test' | 'save' | 'forget'>();

  useEffect(() => {
    // Two calls because they answer different questions: the connection record
    // has the address, the live status has whether the socket is actually up.
    api
      .getHaConnection()
      .then((current) => {
        setConfigured(current.configured ? current : null);
        setViaAddon(current.via === 'addon');
        setViaOAuth(current.via === 'oauth');
        // A house that pasted a token keeps the token form open: that is its way in.
        if (current.via === 'token') setUseToken(true);
        if (current.configured && outcome === 'signed-in') onSaved?.();
        if (current.base_url) setBaseUrl(current.base_url);
      })
      .catch(() => setConfigured(null));
    api
      .haStatus()
      .then((info) => {
        setConnected(info.connected);
        setVersion(info.ha_version ?? null);
      })
      .catch(() => undefined);
  }, []);

  // As an add-on there is no token here to test with: the test is whether the
  // Supervisor's connection is up, which is what the server already knows.
  const testAddon = () =>
    track('test', () =>
      run(t('admin.homeAssistant.testing'), async () => {
        const info = await api.haStatus();
        setConnected(info.connected);
        setVersion(info.ha_version ?? null);
        if (!info.connected) {
          throw new Error(t('admin.homeAssistant.notAnswering'));
        }
        return t('admin.homeAssistant.connectedTo', { name: haVersion(info.ha_version) });
      }));

  const discover = () =>
    track('discover', () =>
      run(t('admin.homeAssistant.looking'), async () => {
        const { instances } = await api.discoverHa();
        setFound(instances);
        if (instances.length === 1 && instances[0]?.base_url) {
          setBaseUrl(instances[0].base_url);
        }
        // An empty result is the everyday case behind a Docker bridge, and the
        // address field is right there — so it is a fact, not a failure.
        return instances.length
          ? t('admin.homeAssistant.foundInstances', { count: instances.length })
          : t('admin.homeAssistant.nothingAnswered');
      }));

  // Sign in with Home Assistant (the default, §15.1): the browser goes to Home
  // Assistant's own sign-in page and comes back here with the outcome.
  const signIn = () =>
    track('signin', () =>
      run(t('admin.homeAssistant.opening'), async () => {
        // Not an address at all (422), or nobody home there: said here, not by
        // the browser's own error page.
        const started = await api.startHaSignIn(baseUrl, back).catch((cause: unknown) => {
          if (cause instanceof ApiError && cause.status === 422) return { ok: false as const, reason: 'invalid_url' as const };
          throw cause;
        });
        if (!started.ok) throw new Error(haProblem(started));
        window.location.assign(started.authorize_url);
        return t('admin.homeAssistant.opening');
      }));

  const test = () =>
    track('test', () =>
      run(t('admin.homeAssistant.testing'), async () => {
        const result = await api.testHa(baseUrl, token);
        if (!result.ok) throw new Error(haProblem(result));
        setTested({ baseUrl, token });
        return t('admin.homeAssistant.connectedSave', { found: haFound(result) });
      }));

  const save = () =>
    track('save', () =>
      run(t('admin.homeAssistant.saving'), async () => {
        const result = await api.saveHa(baseUrl, token);
        if (!result.ok) throw new Error(t('admin.homeAssistant.savedFailed'));
        setToken('');
        setTested(null);
        setConfigured({ base_url: baseUrl });
        setConnected(true);
        setVersion(result.ha_version ?? null);
        onSaved?.();
        return t('admin.homeAssistant.savedConnected', { version: result.ha_version });
      }));

  const forgetHa = () =>
    track('forget', () =>
      run(t('admin.homeAssistant.forgetting'), async () => {
        const done = await forget(
          t('admin.depName.home_assistant'),
          t('admin.homeAssistant.forgetBody'),
          () => api.forgetHa(),
        );
        if (!done) return t('admin.homeAssistant.nothingChanged');
        setConfigured(null);
        setConnected(false);
        setVersion(null);
        setToken('');
        setTested(null);
        return t('admin.homeAssistant.forgotten');
      }));

  const canTest = Boolean(baseUrl && token);
  const canSave = tested !== null && tested.baseUrl === baseUrl && tested.token === token;
  const state: ConnectionState = connected ? 'connected' : configured ? 'configured' : 'unconfigured';

  if (viaAddon) {
    return (
      <Section
        id="connection-ha"
        title={t('admin.depName.home_assistant')}
        hint={t('admin.homeAssistant.hint')}
        actions={<StateChip state={state} detail={version ? haVersion(version) : null} />}
      >
        <p className="m-0">{t('admin.homeAssistant.viaAddon')}</p>
        <ActionRow>
          <Button onClick={testAddon} disabled={pending !== null} state={pending === 'test' ? 'loading' : 'idle'}>
            {pending === 'test' ? t('admin.homeAssistant.testing') : t('admin.homeAssistant.test')}
          </Button>
        </ActionRow>
        <StatusLine status={status} />
      </Section>
    );
  }

  return (
    <Section
      id="connection-ha"
      title={t('admin.depName.home_assistant')}
      hint={t('admin.homeAssistant.hint')}
      actions={<StateChip state={state} detail={version ? haVersion(version) : null} />}
    >
      <Field label={t('admin.homeAssistant.address')} hint={t('admin.homeAssistant.addressHint')} className="max-w-[32rem]">
        <Input
          value={baseUrl}
          placeholder="http://homeassistant.local:8123"
          autoComplete="off"
          onChange={(event) => setBaseUrl(event.target.value)}
        />
      </Field>
      {found && found.length > 0 && (
        <div className="hda-chips" aria-label={t('admin.homeAssistant.instances')}>
          {found.map((instance) => (
            <ChipButton
              key={`${instance.name}-${instance.base_url}`}
              tone="plain"
              pressed={Boolean(instance.base_url) && instance.base_url === baseUrl}
              onClick={() => setBaseUrl(instance.base_url ?? '')}
              title={instance.name}
            >
              {/* The chip's own ink, so the pressed (accent-filled) one stays readable. */}
              <span className="font-mono">{instance.base_url ?? instance.name}</span>
              {instance.version ? <span className="font-medium text-ink-2 in-aria-pressed:text-inherit in-aria-pressed:opacity-80">{instance.version}</span> : null}
            </ChipButton>
          ))}
        </div>
      )}

      <ActionRow>
        <Button onClick={discover} disabled={pending !== null} state={pending === 'discover' ? 'loading' : 'idle'}>
          {pending === 'discover' ? t('admin.homeAssistant.looks') : t('admin.homeAssistant.find')}
        </Button>
        {!useToken ? (
          <Button
            variant="primary"
            onClick={signIn}
            disabled={!baseUrl || pending !== null}
            state={pending === 'signin' ? 'loading' : 'idle'}
          >
            {pending === 'signin' ? t('admin.homeAssistant.opens') : viaOAuth ? t('admin.homeAssistant.signInAgain') : t('admin.homeAssistant.signIn')}
          </Button>
        ) : null}
        {configured ? (
          <Button variant="danger" onClick={forgetHa} disabled={pending !== null} state={pending === 'forget' ? 'loading' : 'idle'}>
            {pending === 'forget' ? t('admin.homeAssistant.forgetting') : t('admin.homeAssistant.forget')}
          </Button>
        ) : null}
      </ActionRow>
      {viaOAuth && configured ? <p className="m-0 text-sm text-ink-2">{t('admin.homeAssistant.oauthNote')}</p> : null}

      {/* The fallback (§15.1): a long-lived token, for a Home Assistant this
          browser cannot reach, or a house that already uses one. */}
      <button type="button" className="hda-btn hda-btn--quiet hda-btn--sm justify-self-start" aria-expanded={useToken} onClick={() => setUseToken((open) => !open)}>
        {useToken ? t('admin.homeAssistant.signInInstead') : t('admin.homeAssistant.useToken')}
      </button>
      {useToken ? (
        <>
          {tokenHelp}
          <Field
            label={t('admin.homeAssistant.token')}
            className="max-w-[32rem]"
            hint={configured && !viaOAuth
              ? t('admin.homeAssistant.tokenStored')
              : t('admin.homeAssistant.tokenHow')}
          >
            <Input
              type="password"
              value={token}
              autoComplete="off"
              placeholder={configured && !viaOAuth ? '••••••••' : ''}
              onChange={(event) => setToken(event.target.value)}
            />
          </Field>
          <ActionRow>
            <Button onClick={test} disabled={!canTest || pending !== null} state={pending === 'test' ? 'loading' : 'idle'}>
              {pending === 'test' ? t('admin.homeAssistant.testing') : t('admin.homeAssistant.test')}
            </Button>
            <Button
              variant="primary"
              onClick={save}
              disabled={!canSave || pending !== null}
              state={pending === 'save' ? 'loading' : 'idle'}
              title={canSave ? undefined : t('admin.homeAssistant.testFirst')}
            >
              {pending === 'save' ? t('admin.homeAssistant.saving') : t('admin.homeAssistant.save')}
            </Button>
          </ActionRow>
        </>
      ) : null}
      <StatusLine status={status ?? signInOutcome(outcome)} />
    </Section>
  );
}
