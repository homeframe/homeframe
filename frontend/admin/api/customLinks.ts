/** Admin API: custom links (backend api/custom_links.py, #339). The links are the board's own and save with it. */

import { request } from './http';

/** One of Home Assistant's sidebar pages, as a link a board could hold. */
export interface HaPanel {
  title: string;
  url: string;
  path: string;
}

export const customLinksApi = {
  /** Home Assistant's sidebar pages that are an app's or a dashboard's own, by title. */
  haPanels: () => request<{ panels: HaPanel[]; base: string }>('GET', '/api/links/ha-panels'),
  /** Whether the site at `url` lets this origin show it in a frame (#398): true, false, or null when it can't be told. */
  linkCheck: (url: string, origin: string | null) => request<{ frames: boolean | null }>('POST', '/api/links/check', { url, origin }),
};
