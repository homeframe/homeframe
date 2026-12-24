/**
 * The clock faces a resting wall or tablet can wear (#308): offered on a
 * screensaver (Screensavers) and on a screen's own Night and resting form
 * (Panels.tsx). The values are the server's (backend models/clock_face.py);
 * the labels are the ones docs/help/clock-faces.md uses.
 *
 * A function, not a constant: the admin's catalog may load after this module.
 */

import type { ClockFace } from '../../api';
import { t } from '../../../src/core/i18n.js';

export const CLOCK_FACES: ClockFace[] = ['classic', 'big', 'analog', 'word', 'flip', 'night'];

export const clockFaces = (): Array<[ClockFace, string]> =>
  CLOCK_FACES.map((face) => [face, t(`admin.screensaver.face.${face}`)]);
