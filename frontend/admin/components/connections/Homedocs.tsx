/**
 * Homedocs: the house guide the TVs show. Only a share link: it needs no
 * sign-in, so whoever has it can read the pages, and it is kept like a
 * password (never sent back here). Saving asks Homedocs for the pages the
 * link shares and keeps it only when there are some.
 */

import { useEffect, useState } from 'react';

import { t } from '../../../src/core/i18n.js';
import { api } from '../../api';
import { StatusLine, useAction } from '../action';
import { Section } from '../Shell';
import { Button, Check, Field, Input } from '../ui/ad';
import { ActionRow, StateChip, usePending } from './shared';

export function Homedocs() {
  const [link, setLink] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [configured, setConfigured] = useState(false);
  const [readers, setReaders] = useState({ guests: false, kids: false });
  const { status, run } = useAction();
  const { pending, track } = usePending<'save' | 'forget' | 'options'>();

  useEffect(() => {
    api.getHouseGuide().then((current) => {
      setConfigured(current.configured);
      setBaseUrl(current.base_url);
      setReaders({ guests: current.guests, kids: current.kids });
    }).catch(() => undefined);
  }, []);

  const save = () => track('save', () => run(t('admin.homedocs.saving'), async () => {
    const saved = await api.saveHouseGuide({ link });
    setConfigured(true);
    setBaseUrl(saved.base_url);
    setReaders({ guests: saved.guests, kids: saved.kids });
    setLink('');
    return t('admin.homedocs.saved', { count: saved.pages });
  }));

  const forget = () => track('forget', () => run(t('admin.homedocs.forgetting'), async () => {
    await api.forgetHouseGuide();
    setConfigured(false);
    setBaseUrl('');
    setReaders({ guests: false, kids: false });
    return t('admin.homedocs.forgotten');
  }));

  const allow = (change: { guests?: boolean; kids?: boolean }) => track('options', () => run(t('admin.homedocs.savingOptions'), async () => {
    const saved = await api.houseGuideOptions(change);
    setReaders({ guests: saved.guests, kids: saved.kids });
    return t('admin.homedocs.savedOptions');
  }));

  return (
    <Section
      id="connection-homedocs"
      title={t('admin.homedocs.title')}
      hint={t('admin.homedocs.hint')}
      actions={<StateChip state={configured ? 'connected' : 'unconfigured'} detail={baseUrl || null} />}
    >
      <Field label={t('admin.homedocs.link')} hint={t('admin.homedocs.linkHint')}>
        <Input
          mono
          value={link}
          autoComplete="off"
          onChange={(event) => setLink(event.target.value)}
        />
      </Field>
      <p className="hda-hint">{t('admin.homedocs.readers')}</p>
      <ActionRow>
        <Button
          variant="primary"
          disabled={!link.trim() || pending !== null}
          onClick={save}
          state={pending === 'save' ? 'loading' : 'idle'}
        >
          {pending === 'save' ? t('admin.homedocs.saving') : configured ? t('admin.homedocs.replace') : t('admin.homedocs.save')}
        </Button>
        {configured ? (
          <Button variant="quiet" disabled={pending !== null} onClick={forget} state={pending === 'forget' ? 'loading' : 'idle'}>
            {t('admin.homedocs.forget')}
          </Button>
        ) : null}
      </ActionRow>
      <StatusLine status={status} />
      {configured ? (
        <>
          <Check
            label={t('admin.homedocs.guests')}
            checked={readers.guests}
            disabled={pending !== null}
            onChange={(event) => void allow({ guests: event.target.checked })}
          />
          <p className="hda-hint">{t('admin.homedocs.guestsHint')}</p>
          <Check
            label={t('admin.homedocs.kids')}
            checked={readers.kids}
            disabled={pending !== null}
            onChange={(event) => void allow({ kids: event.target.checked })}
          />
          <p className="hda-hint">{t('admin.homedocs.kidsHint')}</p>
        </>
      ) : null}
    </Section>
  );
}
