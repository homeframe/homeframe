/** Signed out: one sentence and the way in — or, on a fresh install, the first account. */

import { useEffect, useState } from 'react';

import { api, ApiError } from '../api';
import { MIN_LENGTH } from './ChangePassword';
import { Button, Field, Input, Status } from './ui/ad';
import { basePath, withBase } from '../lib/base';
import { browserLanguage, browserZone } from '../lib/thisBrowser';
import { t } from '../../src/core/i18n.js';

export function SignInNotice() {
  // Inside Home Assistant (the add-on's ingress) Home Assistant signs people
  // in, and its ingress answers /login with a bare 401: a reload is the way
  // back in (#296).
  if (basePath()) {
    return (
      <div className="hda-boot p-lg">
        <h1 className="hda-h2 text-ink">{t('admin.signIn.ingress.title')}</h1>
        <p className="m-0">{t('admin.signIn.ingress.line')}</p>
        <button type="button" className="hda-btn hda-btn--primary mt-sm justify-self-center" onClick={() => window.location.reload()}>
          {t('admin.signIn.ingress.reload')}
        </button>
      </div>
    );
  }
  const next = encodeURIComponent(`${window.location.pathname}${window.location.hash}`);
  return (
    <div className="hda-boot p-lg">
      <h1 className="hda-h2 text-ink">Sign in to continue</h1>
      <p className="m-0">The admin needs an admin session.</p>
      <a className="hda-btn hda-btn--primary mt-sm justify-self-center" href={withBase(`/login?next=${next}`)}>Sign in</a>
    </div>
  );
}

/** Same rule as the server's: a letter or digit, then letters, digits, `_` and `-`. */
const USERNAME = /^[a-zA-Z0-9][a-zA-Z0-9_-]*$/;

/**
 * A fresh install has nobody to sign in as. The first account is created here,
 * signed straight in, and taken to Connections — Home Assistant is the next
 * thing it needs. The server closes this for good once any account exists.
 */
export function FirstRun() {
  const [username, setUsername] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // From outside the home network the server asks for the one-time code it
  // printed in its log (auth/setup_code.py).
  const [codeNeeded, setCodeNeeded] = useState(false);
  const [code, setCode] = useState('');

  useEffect(() => {
    let live = true;
    Promise.resolve()
      .then(() => api.setupStatus())
      .then((found) => { if (live) setCodeNeeded(Boolean(found?.code_needed)); }, () => {});
    return () => { live = false; };
  }, []);

  const badName = username.length > 0 && !USERNAME.test(username);
  const tooShort = password.length > 0 && password.length < MIN_LENGTH;
  const mismatch = confirm.length > 0 && confirm !== password;
  const ready = USERNAME.test(username) && password.length >= MIN_LENGTH && confirm === password
    && (!codeNeeded || code.trim().length > 0);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.createAdmin({
        username, display_name: name.trim(), password, ...(codeNeeded ? { setup_code: code.trim() } : {}),
        // The house starts in this browser's language and time (api/setup.py).
        ...(browserLanguage() ? { locale: browserLanguage() } : {}), time_zone: browserZone(),
      });
      // Straight into the guided setup (components/SetupGuide.tsx).
      window.location.hash = '#/settings/guide';
      window.location.reload();
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 403) setCodeNeeded(true);
      setError(cause instanceof ApiError ? cause.message : t('admin.signIn.first.failed'));
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-full place-items-center bg-paper p-xl text-ink">
      <div className="hda-surface grid w-full max-w-[32rem] gap-md">
        <h1 className="hda-h2">{t('admin.signIn.first.title')}</h1>
        <p className="m-0 text-sm text-ink-2">
          {t('admin.signIn.first.intro')}
        </p>
        <form className="hda-stack" onSubmit={submit}>
          {codeNeeded && (
            <Field label={t('admin.signIn.code.label')} hint={t('admin.signIn.code.hint')}>
              <Input
                mono
                autoComplete="one-time-code"
                autoCapitalize="characters"
                spellCheck={false}
                value={code}
                onChange={(event) => setCode(event.target.value)}
                maxLength={64}
                required
                autoFocus
              />
            </Field>
          )}
          <div className="hda-fields hda-fields--pair">
            <Field
              label={t('admin.signIn.first.username')}
              hint={t('admin.signIn.first.usernameHint')}
              error={badName ? t('admin.signIn.first.usernameBad') : undefined}
            >
              <Input
                mono
                autoComplete="username"
                value={username}
                onChange={(event) => setUsername(event.target.value.trim())}
                aria-invalid={badName || undefined}
                maxLength={64}
                required
                autoFocus={!codeNeeded}
              />
            </Field>
            <Field label={t('admin.signIn.first.name')} hint={t('admin.signIn.first.nameHint')}>
              <Input autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} maxLength={128} />
            </Field>
          </div>
          <div className="hda-fields hda-fields--pair">
            <Field label={t('admin.signIn.first.password')} hint={tooShort ? t('admin.signIn.first.passwordMore', { count: MIN_LENGTH - password.length }) : t('admin.signIn.first.passwordHint', { count: MIN_LENGTH })}>
              <Input
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </Field>
            <Field label={t('admin.signIn.first.again')} error={mismatch ? t('admin.signIn.first.mismatch') : undefined}>
              <Input
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(event) => setConfirm(event.target.value)}
                aria-invalid={mismatch || undefined}
                required
              />
            </Field>
          </div>
          <div className="hda-row">
            <Button type="submit" variant="primary" disabled={!ready || busy} state={busy ? 'loading' : 'idle'}>
              {busy ? t('admin.signIn.first.creating') : t('admin.signIn.first.create')}
            </Button>
            <Status status={error ? { tone: 'error', message: error } : null} className="hda-grow" />
          </div>
        </form>
      </div>
    </div>
  );
}
