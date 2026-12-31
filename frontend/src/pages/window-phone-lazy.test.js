// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { _resetAppAnswer, appLayoutFor, phonePart, primePhone } from './window-phone-lazy.js';

afterEach(() => _resetAppAnswer());

describe("a phone's boot starts before its board is drawn (#327)", () => {
  it("takes the page's answer, asks the server nothing, and fetches the phone page's code", async () => {
    const api = { appLayout: vi.fn(() => Promise.resolve({ layout: { tabs: [] } })) };
    const loading = vi.spyOn(phonePart, 'load');
    primePhone({ app: null, api }, '');
    expect(loading).toHaveBeenCalledTimes(1);
    expect(await appLayoutFor({ live: { api } }, '')).toBeNull();
    expect(api.appLayout).not.toHaveBeenCalled();
    loading.mockRestore();
  });

  it('a layout in the page is the answer the face draws', async () => {
    const app = { layout: { tabs: [{ kind: 'home' }] } };
    primePhone({ app, api: {} }, '');
    expect(await appLayoutFor({ live: {} }, '')).toBe(app);
  });

  it("without an answer in the page (it could not read one), the phone asks once", async () => {
    const api = { appLayout: vi.fn(() => Promise.resolve(null)) };
    primePhone({ api }, '');
    expect(await appLayoutFor({ live: { api } }, '')).toBeNull();
    expect(api.appLayout).toHaveBeenCalledTimes(1);
  });

  it("a preview's pin wins over the page", async () => {
    primePhone({ app: { layout: { tabs: [] } }, api: {} }, '?app=0');
    expect(await appLayoutFor({ live: {} }, '?app=0')).toBeNull();
  });
});
