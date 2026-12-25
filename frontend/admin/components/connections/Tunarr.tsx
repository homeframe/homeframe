/**
 * Tunarr (#310): live TV channels made from the house's Plex, Jellyfin or
 * Emby library. Only an address: Tunarr has no sign-in by default. Saving
 * asks Tunarr for its version and keeps the address only when it answers, so
 * a typo never saves. The TVs play the channels through Homeframe, each
 * movie's sound converted so every TV plays it (on unless turned off: then
 * the TVs play them straight from the same address).
 */

import { useEffect, useState } from 'react';

import { t } from '../../../src/core/i18n.js';
import { api } from '../../api';
import { StatusLine, useAction } from '../action';
import { Section } from '../Shell';
import { Button, Check, Field, Input } from '../ui/ad';
import { ActionRow, StateChip, usePending, type ConnectionState } from './shared';

export function Tunarr() {
  const [baseUrl, setBaseUrl] = useState('');
  const [configured, setConfigured] = useState(false);
  const [version, setVersion] = useState('');
  const [convert, setConvert] = useState(true);
  const [soundAvailable, setSoundAvailable] = useState(true);
  const { status, run } = useAction();
  const { pending, track } = usePending<'save' | 'forget' | 'options'>();

  const show = (current: { convert_sound?: boolean; sound_available?: boolean }) => {
    setConvert(current.convert_sound !== false);
    setSoundAvailable(current.sound_available !== false);
  };

  useEffect(() => {
    api.getTunarr().then((current) => {
      setConfigured(current.configured);
      setVersion(current.version);
      show(current);
      if (current.base_url) setBaseUrl(current.base_url);
    }).catch(() => undefined);
  }, []);

  const save = () => track('save', () => run(t('admin.tunarr.saving'), async () => {
    const saved = await api.saveTunarr({ base_url: baseUrl });
    setConfigured(true);
    setVersion(saved.version);
    setBaseUrl(saved.base_url);
    show(saved);
    return t('admin.tunarr.saved', { version: saved.version, count: saved.channels });
  }));

  const forget = () => track('forget', () => run(t('admin.tunarr.forgetting'), async () => {
    await api.forgetTunarr();
    setConfigured(false);
    setVersion('');
    return t('admin.tunarr.forgotten');
  }));

  const setSound = (on: boolean) => track('options', () => run(t('admin.tunarr.savingOptions'), async () => {
    show(await api.tunarrOptions({ convert_sound: on }));
    return t('admin.tunarr.savedOptions');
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
      {configured ? (
        <>
          <Check
            label={t('admin.tunarr.convertSound')}
            checked={convert}
            disabled={pending !== null}
            onChange={(event) => void setSound(event.target.checked)}
          />
          <p className="hda-hint">
            {soundAvailable ? t('admin.tunarr.convertSoundHint') : t('admin.tunarr.convertSoundUnavailable')}
          </p>
        </>
      ) : null}
    </Section>
  );
}
