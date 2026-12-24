/**
 * Tunarr (#310): live TV channels made from the house's Plex, Jellyfin or
 * Emby library. Only an address: Tunarr has no sign-in by default. Saving
 * asks Tunarr for its version and keeps the address only when it answers, so
 * a typo never saves. The TVs play the channels from the same address.
 */

import { useEffect, useState } from 'react';

import { t } from '../../../src/core/i18n.js';
import { api } from '../../api';
import { StatusLine, useAction } from '../action';
import { Section } from '../Shell';
import { Button, Field, Input } from '../ui/ad';
import { ActionRow, StateChip, usePending, type ConnectionState } from './shared';

export function Tunarr() {
  const [baseUrl, setBaseUrl] = useState('');
  const [configured, setConfigured] = useState(false);
  const [version, setVersion] = useState('');
  const { status, run } = useAction();
  const { pending, track } = usePending<'save' | 'forget'>();

  useEffect(() => {
    api.getTunarr().then((current) => {
      setConfigured(current.configured);
      setVersion(current.version);
      if (current.base_url) setBaseUrl(current.base_url);
    }).catch(() => undefined);
  }, []);

  const save = () => track('save', () => run(t('admin.tunarr.saving'), async () => {
    const saved = await api.saveTunarr({ base_url: baseUrl });
    setConfigured(true);
    setVersion(saved.version);
    setBaseUrl(saved.base_url);
    return t('admin.tunarr.saved', { version: saved.version, count: saved.channels });
  }));

  const forget = () => track('forget', () => run(t('admin.tunarr.forgetting'), async () => {
    await api.forgetTunarr();
    setConfigured(false);
    setVersion('');
    return t('admin.tunarr.forgotten');
  }));

  const state: ConnectionState = configured ? 'connected' : 'unconfigured';

  return (
    <Section
      id="connection-tunarr"
      title={t('admin.tunarr.title')}
      hint={t('admin.tunarr.hint')}
      actions={<StateChip state={state} detail={version ? t('admin.tunarr.version', { version }) : null} />}
    >
      <Field label={t('admin.tunarr.address')} hint={t('admin.tunarr.addressHint')}>
        <Input
          mono
          value={baseUrl}
          autoComplete="off"
          onChange={(event) => setBaseUrl(event.target.value)}
        />
      </Field>
      <p className="hda-hint">{t('admin.tunarr.cost')}</p>
      <ActionRow>
        <Button
          variant="primary"
          disabled={!baseUrl.trim() || pending !== null}
          onClick={save}
          state={pending === 'save' ? 'loading' : 'idle'}
        >
          {pending === 'save' ? t('admin.tunarr.saving') : t('admin.tunarr.save')}
        </Button>
        {configured ? (
          <Button variant="quiet" disabled={pending !== null} onClick={forget} state={pending === 'forget' ? 'loading' : 'idle'}>
            {t('admin.tunarr.forget')}
          </Button>
        ) : null}
      </ActionRow>
      <StatusLine status={status} />
    </Section>
  );
}
