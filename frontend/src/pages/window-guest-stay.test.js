import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('../runtime/api.js', () => ({ sendJson: vi.fn() }));

import { sendJson } from '../runtime/api.js';
import { getGuestStay, setGuestStay } from '../core/guest-stay.js';
import { guestRoomFor, guestStayPart, untilWords } from './window-guest-stay.js';

const OFFICE = { id: 'office', name: 'Office', on: true, until: '2026-12-31T11:00:00' };

afterEach(() => {
  setGuestStay([]);
  sendJson.mockReset();
  document.body.replaceChildren();
});

describe('Guest staying (#410)', () => {
  it('finds a house-menu room by its lights, else its name', () => {
    setGuestStay([OFFICE]);
    const registry = { 'light.desk': { area_id: 'office' } };
    expect(guestRoomFor({ label: 'Study', lights: ['light.desk'] }, registry)?.id).toBe('office');
    expect(guestRoomFor({ label: 'office', lights: [] }, {})?.id).toBe('office');
    expect(guestRoomFor({ label: 'Kitchen', lights: ['light.k'] }, {})).toBeNull();
    setGuestStay([]);
    expect(guestRoomFor({ label: 'office' }, {})).toBeNull();
  });

  it('says when it ends: today, tomorrow, another day, or never', () => {
    const now = new Date(2026, 11, 30, 22, 0);
    expect(untilWords(new Date(2026, 11, 31, 11, 0).toISOString(), now)).toMatch(/^Until tomorrow, 11:00/);
    expect(untilWords(new Date(2026, 11, 30, 23, 0).toISOString(), now)).toMatch(/^Until 11:00/);
    expect(untilWords(new Date(2027, 0, 1, 11, 0).toISOString(), now)).toMatch(/^Until Friday, 11:00/);
    expect(untilWords(null, now)).toBe('Until you turn it off');
  });

  it('switches the room off and on, and follows what the server says', async () => {
    setGuestStay([OFFICE]);
    const part = guestStayPart('office');
    document.body.append(part.root);
    const control = part.root.querySelector('.hd-win__switch');
    expect(control.classList.contains('is-on')).toBe(true);
    expect(control.getAttribute('aria-pressed')).toBe('true');

    sendJson.mockResolvedValueOnce({ ...OFFICE, on: false, until: null });
    control.click();
    await vi.waitFor(() => expect(getGuestStay()[0].on).toBe(false));
    expect(sendJson).toHaveBeenCalledWith('PUT', '/api/guest-stay/office', { on: false });
    expect(part.root.querySelector('.hd-win__row-level').textContent).toBe('Off');

    // A push from another screen.
    setGuestStay([{ ...OFFICE, until: null }]);
    expect(control.classList.contains('is-on')).toBe(true);
    expect(part.root.querySelector('.hd-win__row-level').textContent).toBe('Until you turn it off');
  });

  it('moves the end an hour later', async () => {
    setGuestStay([OFFICE]);
    const part = guestStayPart('office', { titled: false });
    document.body.append(part.root);
    sendJson.mockResolvedValueOnce(OFFICE);
    const later = [...part.root.querySelectorAll('button')].find((b) => b.textContent === 'An hour later');
    later.click();
    await vi.waitFor(() => expect(sendJson).toHaveBeenCalled());
    const [, , body] = sendJson.mock.calls[0];
    expect(body.on).toBe(true);
    expect(new Date(body.until).getTime() - new Date(OFFICE.until).getTime()).toBe(3_600_000);
  });

  it('says why when the server refuses', async () => {
    setGuestStay([OFFICE]);
    const say = vi.fn();
    const part = guestStayPart('office', { say });
    document.body.append(part.root);
    sendJson.mockRejectedValueOnce({ detail: { error: 'A room\'s screen switches its own room only.' } });
    part.root.querySelector('.hd-win__switch').click();
    await vi.waitFor(() => expect(say).toHaveBeenCalledWith("A room's screen switches its own room only."));
  });
});
