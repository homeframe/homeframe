/**
 * The heating schedule's house settings (#398, backend api/heating.py): which
 * thermostats have a schedule and whether each is on, who may change one on a
 * screen (anyone who may set that thermostat, or only with a grown-up's PIN),
 * whether Kid screens see it, and what happens while everyone is out.
 *
 * The times and temperatures themselves are changed on the thermostat's own
 * screen, on a wall or a phone (src/detail/heating.js), where the family
 * changes them too; a thermostat added here starts with a plain schedule.
 * Adding the first one turns the feature on (features/gates.py
 * `switch_on_use`). Edits are a draft until Save.
 */

import { useEffect, useState } from 'react';

import { ApiError } from '../api';
import { heatingApi, type HeatingSettings, type HeatingSettingsBody } from '../api/heating';
import { useUnsaved } from '../hooks/useUnsavedGuard';
import { isolate } from '../../src/core/format.js';
import { t } from '../../src/core/i18n.js';
import { EntityPicker } from './EntityPicker';
import { Section } from './Shell';
import { Button, Check, EmptyState, Field, Input, Note, Segmented, Status, Switch, Table } from './ui/ad';

type Feedback = { tone: 'ok' | 'error'; message: string } | null;

/** What Save sends: the house's choices and each thermostat's on/off (its plan stays as saved). */
export function bodyOf(form: HeatingSettings): HeatingSettingsBody {
  return {
    lock: form.lock,
    hide_from_kids: form.hide_from_kids,
    away: form.away,
    away_temp: form.away_temp,
    away_entity: form.away_entity,
    schedules: form.schedules.map((row) => (row.days && Object.keys(row.days).length
      ? { entity_id: row.entity_id, on: row.on, by_day: row.by_day, days: row.days }
      : { entity_id: row.entity_id, on: row.on })),
  };
}

function nowWords(form: HeatingSettings, entityId: string): string {
  const status = form.status[entityId];
  const temp = status?.now?.temp;
  if (temp === undefined || temp === null) return t('admin.heatingSchedule.nowNone');
  if (status?.away) return t('admin.heatingSchedule.nowAway', { temp });
  if (status?.held) return t('admin.heatingSchedule.nowHeld', { temp });
  return t('admin.heatingSchedule.nowTemp', { temp });
}

export function HeatingSchedule() {
  const [saved, setSaved] = useState<HeatingSettings | null>(null);
  const [form, setForm] = useState<HeatingSettings | null>(null);
  const [status, setStatus] = useState<Feedback>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    heatingApi
      .heatingSettings()
      .then((body) => {
        setSaved(body);
        setForm(body);
      })
      .catch((error) => setStatus({ tone: 'error', message: (error as ApiError).message }));
  }, []);

  const dirty = form !== null && saved !== null
    && JSON.stringify(bodyOf(form)) !== JSON.stringify(bodyOf(saved));
  useUnsaved(dirty, t('admin.heatingSchedule.unsavedWhat'));

  const set = (patch: Partial<HeatingSettings>) => setForm((current) => (current ? { ...current, ...patch } : current));

  const save = async () => {
    if (!form) return;
    setSaving(true);
    try {
      const next = await heatingApi.saveHeatingSettings(bodyOf(form));
      setSaved(next);
      setForm(next);
      setStatus({ tone: 'ok', message: t('admin.heatingSchedule.saved') });
    } catch (error) {
      setStatus({ tone: 'error', message: (error as ApiError).message });
    } finally {
      setSaving(false);
    }
  };

  const addPicker = (
    <EntityPicker
      label={t('admin.heatingSchedule.add')}
      value={null}
      domains={['climate']}
      onChange={(entityId) => {
        if (!entityId) return;
        setForm((current) => (!current || current.schedules.some((row) => row.entity_id === entityId) ? current
          : { ...current, schedules: [...current.schedules, { entity_id: entityId, on: true, by_day: false, days: {} }] }));
      }}
    />
  );

  return (
    <Section
      id="heating-schedule"
      title={t('admin.heatingSchedule.title')}
      hint={t('admin.heatingSchedule.hint')}
      actions={
        <Button
          variant="primary"
          state={saving ? 'loading' : 'idle'}
          disabled={!dirty || saving}
          onClick={() => void save()}
        >
          {saving ? t('admin.heatingSchedule.saving') : t('admin.heatingSchedule.save')}
        </Button>
      }
    >
      {form === null && !status && <p className="hda-empty">{t('admin.heatingSchedule.loading')}</p>}

      {form !== null && !form.feature_on && <Note>{t('admin.heatingSchedule.featureOff')}</Note>}

      {form !== null && (form.schedules.length ? (
        <Table>
          <thead>
            <tr>
              <th scope="col">{t('admin.heatingSchedule.col.thermostat')}</th>
              <th scope="col">{t('admin.heatingSchedule.col.now')}</th>
              <th scope="col">{t('admin.heatingSchedule.col.on')}</th>
              <th scope="col"><span className="hda-sr-only">{t('admin.heatingSchedule.col.actions')}</span></th>
            </tr>
          </thead>
          <tbody>
            {form.schedules.map((row, index) => {
              const name = form.names[row.entity_id] ?? row.entity_id;
              return (
                <tr key={row.entity_id}>
                  <td>
                    <span className="hda-table__name">{name}</span>
                    <code className="hda-id">{row.entity_id}</code>
                  </td>
                  <td className="tabular-nums">{nowWords(form, row.entity_id)}</td>
                  <td>
                    <Switch
                      checked={row.on}
                      label={t('admin.heatingSchedule.onFor', { name: isolate(name) })}
                      onChange={(on) => set({ schedules: form.schedules.map((r, i) => (i === index ? { ...r, on } : r)) })}
                    />
                  </td>
                  <td>
                    <div className="hda-table__actions">
                      <Button
                        size="tiny"
                        variant="quiet"
                        onClick={() => set({ schedules: form.schedules.filter((_, i) => i !== index) })}
                      >
                        {t('admin.heatingSchedule.remove')}
                      </Button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      ) : (
        // None yet: the way forward is the picker itself.
        <EmptyState title={t('admin.heatingSchedule.none')} action={addPicker}>
          {t('admin.heatingSchedule.addHint')}
        </EmptyState>
      ))}

      {form !== null && (
        <>
          {form.schedules.length > 0 && (
            <Field as="div" label={t('admin.heatingSchedule.add')} hint={t('admin.heatingSchedule.addHint')}>
              {addPicker}
            </Field>
          )}
          <Field as="div" label={t('admin.heatingSchedule.lock')} hint={t('admin.heatingSchedule.lockHint')}>
            <Segmented
              label={t('admin.heatingSchedule.lock')}
              value={form.lock}
              onChange={(lock) => set({ lock })}
              options={[
                { value: 'anyone', label: t('admin.heatingSchedule.lock.anyone') },
                { value: 'pin', label: t('admin.heatingSchedule.lock.pin') },
              ]}
            />
          </Field>
          <Check
            label={t('admin.heatingSchedule.kids')}
            checked={form.hide_from_kids}
            onChange={(event) => set({ hide_from_kids: event.target.checked })}
          />
          <Field as="div" label={t('admin.heatingSchedule.away')} hint={t('admin.heatingSchedule.awayHint')}>
            <Segmented
              label={t('admin.heatingSchedule.away')}
              value={form.away}
              onChange={(away) => set({ away })}
              options={[
                { value: 'keep', label: t('admin.heatingSchedule.away.keep') },
                { value: 'skip', label: t('admin.heatingSchedule.away.skip') },
                { value: 'temp', label: t('admin.heatingSchedule.away.temp') },
              ]}
            />
          </Field>
          {form.away === 'temp' && (
            <Field label={t('admin.heatingSchedule.awayTemp', { unit: form.unit })}>
              <Input
                className="hda-input--sm w-22 text-end tabular-nums"
                type="number"
                inputMode="decimal"
                min={form.min}
                max={form.max}
                step={form.step}
                value={form.away_temp}
                onChange={(event) => set({ away_temp: Number(event.target.value) || form.min })}
              />
            </Field>
          )}
          {form.away !== 'keep' && (
            <EntityPicker
              label={t('admin.heatingSchedule.awayEntity')}
              value={form.away_entity || null}
              domains={['input_boolean', 'switch', 'binary_sensor']}
              onChange={(entityId) => set({ away_entity: entityId ?? '' })}
            />
          )}
        </>
      )}
      <Status status={status} />
    </Section>
  );
}
