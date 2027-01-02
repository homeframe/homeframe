/** Admin API: the heating schedules (backend api/heating.py, #398). */

import { request } from './http';

export interface HeatingChange { at: string; temp: number }

export interface HeatingScheduleRow {
  entity_id: string;
  on: boolean;
  by_day: boolean;
  days: Record<string, HeatingChange[]>;
}

export interface HeatingStatus {
  away?: boolean;
  now?: { temp: number; why: string } | null;
  next?: { at: string; temp: number; in_days: number } | null;
  held?: boolean;
}

export interface HeatingSettings {
  unit: 'F' | 'C';
  schedules: HeatingScheduleRow[];
  lock: 'anyone' | 'pin';
  hide_from_kids: boolean;
  away: 'keep' | 'skip' | 'temp';
  away_temp: number;
  away_entity: string;
  feature_on: boolean;
  step: number;
  min: number;
  max: number;
  names: Record<string, string>;
  status: Record<string, HeatingStatus>;
}

export interface HeatingSettingsBody {
  lock: HeatingSettings['lock'];
  hide_from_kids: boolean;
  away: HeatingSettings['away'];
  away_temp: number;
  away_entity: string;
  /** A new thermostat with no `days` starts with the plain schedule. */
  schedules: { entity_id: string; on: boolean; by_day?: boolean; days?: Record<string, HeatingChange[]> }[];
}

export const heatingApi = {
  heatingSettings: () => request<HeatingSettings>('GET', '/api/heating/settings'),
  saveHeatingSettings: (body: HeatingSettingsBody) =>
    request<HeatingSettings>('PUT', '/api/heating/settings', body),
};
