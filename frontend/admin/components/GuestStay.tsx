/**
 * Automations → Ready-made → **A guest staying over** (#410; backend
 * guest_stay/, docs/help/guest-staying.md): which rooms offer the "Guest
 * staying" switch on their walls, the phones, by voice and in Home Assistant,
 * and each room's stay now. Shown once the feature is on (Features → Guest
 * staying over); saves on its own.
 */

import { useEffect, useState } from 'react';

import { api } from '../api';
import type { ApiError, GuestStayAdmin } from '../api';
import { t } from '../../src/core/i18n.js';
import { useAction } from './action';
import { isOn, useFeatures } from './features/useFeatures';
import { Section } from './Shell';
import { Button, Check, FieldGroup, Note, Status } from './ui/ad';

export function GuestStay() {
  const catalog = useFeatures();
  const on = isOn(catalog, 'guest_staying') && Boolean(catalog?.features.some((f) => f.id === 'guest_staying'));
  const [view, setView] = useState<GuestStayAdmin | null>(null);
  const [rooms, setRooms] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { status, run, busy } = useAction();

  useEffect(() => {
    if (!on) return;
    Promise.resolve().then(() => api.guestStay()).then((body) => {
      setView(body);
      setRooms(body.offered);
      setError(null);
    }).catch((cause: ApiError) => setError(cause.message));
  }, [on]);

  if (!on) return null;
  if (error) {
    return <Section id="guest-stay" title={t('admin.moments.guestStay.title')}><Status status={{ tone: 'error', message: error }} /></Section>;
  }
  if (!view) return null;

  const toggle = (id: string, checked: boolean) => setRooms((now) => (checked ? [...now.filter((r) => r !== id), id] : now.filter((r) => r !== id)));
  const save = () => {
    void run(t('admin.moments.saving'), async () => {
      const body = await api.saveGuestStayRooms(rooms);
      setView(body);
      setRooms(body.offered);
      return t('admin.moments.guestStay.saved');
    });
  };
  const staying = view.stays.filter((stay) => stay.on);

  return (
    <Section id="guest-stay" title={t('admin.moments.guestStay.title')} hint={t('admin.moments.guestStay.hint')}>
      <FieldGroup legend={t('admin.moments.guestStay.rooms')} hint={t('admin.moments.guestStay.roomsHint')}>
        {view.rooms.length === 0 ? <Note>{t('admin.moments.guestStay.noRooms')}</Note> : null}
        {view.rooms.map((room) => (
          <Check key={room.id} label={room.name || room.id} checked={rooms.includes(room.id)}
            onChange={(event) => toggle(room.id, event.target.checked)} />
        ))}
      </FieldGroup>
      {staying.length ? (
        <ul className="hda-list" aria-label={t('admin.moments.guestStay.now')}>
          {staying.map((stay) => (
            <li key={stay.id}>
              {stay.until
                ? t('admin.moments.guestStay.until', { room: stay.name, time: new Date(stay.until).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' }) })
                : t('admin.moments.guestStay.open', { room: stay.name })}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="hda-row">
        <Button variant="primary" onClick={save} disabled={busy}>{t('admin.moments.guestStay.save')}</Button>
        {status ? <Status status={status} className="hda-grow" /> : null}
      </div>
    </Section>
  );
}
