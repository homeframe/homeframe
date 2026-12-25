/**
 * HDHomeRun (#314): antenna channels from a SiliconDust network tuner, in the
 * Live TV row and the On TV now tile before the house's Tunarr channels. Only
 * an address: the tuner has no sign-in. Saving asks the tuner for its
 * discover.json and keeps the address only when it answers, so a typo never
 * saves. Find asks for tuners on the network and offers each one it reached.
 * The TVs play the channels straight from the tuner. Below the connection:
 * the guide on or off, and which antenna channel each network is on, for the
 * sports cards ("CBS 7.1"). Nothing here scans for channels or changes the tuner.
 */

import { useEffect, useState } from 'react';

import { t } from '../../../src/core/i18n.js';
import { api } from '../../api';
import type { HdhrFound, HdhrStatus } from '../../api/connections';
import { StatusLine, useAction } from '../action';
import { Section } from '../Shell';
import { Button, Check, Field, FieldGroup, Input, Select } from '../ui/ad';
import { ActionRow, StateChip, usePending, type ConnectionState } from './shared';

/** A network row's select: the guide's pick, "not on the antenna", or a channel. */
const FROM_GUIDE = '';
const NONE = '-';

export function Hdhomerun() {
  const [baseUrl, setBaseUrl] = useState('');
  const [current, setCurrent] = useState<HdhrStatus | null>(null);
  const [found, setFound] = useState<HdhrFound[] | null>(null);
  const { status, run } = useAction();
  const { pending, track } = usePending<'save' | 'forget' | 'find' | 'test' | 'options'>();

  useEffect(() => {
    api.getHdhomerun().then((now) => {
      setCurrent(now);
      if (now.base_url) setBaseUrl(now.base_url);
    }).catch(() => undefined);
  }, []);

  const configured = Boolean(current?.configured);

  const save = (address = baseUrl) => track('save', () => run(t('admin.hdhomerun.saving'), async () => {
    const saved = await api.saveHdhomerun({ base_url: address });
    setCurrent(saved);
    setBaseUrl(saved.base_url);
    setFound(null);
    return t('admin.hdhomerun.saved', { name: saved.name || saved.model, tuners: saved.tuner_count, count: saved.channels.length });
  }));

  const find = () => track('find', () => run(t('admin.hdhomerun.finding'), async () => {
    const { tuners } = await api.findHdhomerun();
    setFound(tuners);
    return tuners.length ? t('admin.hdhomerun.foundSome', { count: tuners.length }) : t('admin.hdhomerun.foundNone');
  }));

  const test = () => track('test', () => run(t('admin.hdhomerun.testing'), async () => {
    const result = await api.testHdhomerun();
    if (!result.ok) throw new Error(result.error);
    const tuners = t('admin.hdhomerun.testTuners', { count: result.tuner_count, free: result.free_tuners });
    const channels = t('admin.hdhomerun.testChannels', { count: result.channels, drm: result.drm_skipped });
    const guide = t(`admin.hdhomerun.testGuide.${result.guide}`);
    return `${tuners} ${channels} ${guide}`;
  }));

  const forget = () => track('forget', () => run(t('admin.hdhomerun.forgetting'), async () => {
    setCurrent(await api.forgetHdhomerun());
    return t('admin.hdhomerun.forgotten');
  }));

  const setOptions = (body: { guide?: boolean; networks?: Record<string, string> }) =>
    track('options', () => run(t('admin.hdhomerun.savingOptions'), async () => {
      setCurrent(await api.hdhomerunOptions(body));
      return t('admin.hdhomerun.savedOptions');
    }));

  const pickNetwork = (network: string, value: string) => {
    const picks = { ...(current?.networks ?? {}) };
    if (value === FROM_GUIDE) delete picks[network];
    else picks[network] = value === NONE ? '' : value;
    void setOptions({ networks: picks });
  };

  const state: ConnectionState = configured ? (current?.error ? 'configured' : 'connected') : 'unconfigured';
  const detail = configured && current
    ? t('admin.hdhomerun.detail', { name: current.name || current.model, tuners: current.tuner_count })
    : null;
  const channelName = (number: string) => {
    const channel = current?.channels.find((c) => c.number === number);
    return channel ? `${channel.number} ${channel.name}` : number;
  };

  return (
    <Section
      id="connection-hdhomerun"
      title={t('admin.hdhomerun.title')}
      hint={t('admin.hdhomerun.hint')}
      actions={<StateChip state={state} detail={detail} />}
    >
      <Field label={t('admin.hdhomerun.address')} hint={t('admin.hdhomerun.addressHint')}>
        <Input
          mono
          value={baseUrl}
          autoComplete="off"
          onChange={(event) => setBaseUrl(event.target.value)}
        />
      </Field>
      {found && found.length ? (
        <ActionRow>
          {found.map((tuner) => (
            <Button key={tuner.base_url} variant="quiet" disabled={pending !== null}
              onClick={() => { setBaseUrl(tuner.base_url); void save(tuner.base_url); }}>
              {t('admin.hdhomerun.useFound', { name: tuner.name || tuner.model, tuners: tuner.tuner_count })}
            </Button>
          ))}
        </ActionRow>
      ) : null}
      <ActionRow>
        <Button
          variant="primary"
          disabled={!baseUrl.trim() || pending !== null}
          onClick={() => void save()}
          state={pending === 'save' ? 'loading' : 'idle'}
        >
          {pending === 'save' ? t('admin.hdhomerun.saving') : t('admin.hdhomerun.save')}
        </Button>
        <Button variant="quiet" disabled={pending !== null} onClick={find} state={pending === 'find' ? 'loading' : 'idle'}>
          {pending === 'find' ? t('admin.hdhomerun.finding') : t('admin.hdhomerun.find')}
        </Button>
        {configured ? (
          <>
            <Button variant="quiet" disabled={pending !== null} onClick={test} state={pending === 'test' ? 'loading' : 'idle'}>
              {pending === 'test' ? t('admin.hdhomerun.testing') : t('admin.hdhomerun.test')}
            </Button>
            <Button variant="quiet" disabled={pending !== null} onClick={forget} state={pending === 'forget' ? 'loading' : 'idle'}>
              {t('admin.hdhomerun.forget')}
            </Button>
          </>
        ) : null}
      </ActionRow>
      <StatusLine status={status} />
      {configured && current ? (
        <>
          <Check
            label={t('admin.hdhomerun.guide')}
            checked={current.guide}
            disabled={pending !== null}
            onChange={(event) => void setOptions({ guide: event.target.checked })}
          />
          <p className="hda-hint">{current.guide_error ? t('admin.hdhomerun.guideFailing') : t('admin.hdhomerun.guideHint')}</p>
          <FieldGroup legend={t('admin.hdhomerun.networks')} hint={t('admin.hdhomerun.networksHint')}>
            {current.network_channels.map((row) => {
              const guideWords = row.from_guide
                ? t('admin.hdhomerun.fromGuide', { channel: channelName(row.number) })
                : t('admin.hdhomerun.fromGuideNone');
              const value = !row.picked ? FROM_GUIDE : row.number || NONE;
              return (
                <Field key={row.network} label={row.network}>
                  <Select value={value} disabled={pending !== null}
                    onChange={(event) => pickNetwork(row.network, event.target.value)}>
                    <option value={FROM_GUIDE}>{guideWords}</option>
                    <option value={NONE}>{t('admin.hdhomerun.notOnAntenna')}</option>
                    {current.channels.map((c) => (
                      <option key={c.number} value={c.number}>{`${c.number} ${c.name}`}</option>
                    ))}
                  </Select>
                </Field>
              );
            })}
          </FieldGroup>
        </>
      ) : null}
    </Section>
  );
}
