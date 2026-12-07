/**
 * The admin's English, on a right-to-left page.
 *
 * A sentence the admin still writes in English has to read as English inside a
 * mirrored page: its number at its own start and its full stop at its own end.
 * What it must not do is reach a person's clipboard with invisible marks in it,
 * or touch a sentence that has nothing in it that could move.
 */
import { render, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { usePageTextIsolation } from './usePageTextIsolation';

const LRI = '\u2066';
const PDI = '\u2069';

function Sample({ sentence, placeholder }: { sentence: string; placeholder?: string }) {
  usePageTextIsolation('rtl');
  return (
    <div>
      <h2>{sentence}</h2>
      <p>Lights off</p>
      <code>{sentence}</code>
      <input placeholder={placeholder ?? ''} readOnly />
    </div>
  );
}

beforeEach(() => { document.documentElement.setAttribute('dir', 'rtl'); });
afterEach(() => { document.documentElement.removeAttribute('dir'); });

describe('English on a right-to-left admin page', () => {
  it('isolates a sentence whose number and full stop could move', () => {
    const { container } = render(<Sample sentence="Everything's working." />);
    expect(container.querySelector('h2')?.textContent).toBe(`${LRI}Everything's working.${PDI}`);
  });

  it('leaves a sentence with nothing that can move alone', () => {
    const { container } = render(<Sample sentence="Everything's working." />);
    expect(container.querySelector('p')?.textContent).toBe('Lights off');
  });

  it('leaves text a person copies out of the page exactly as it is', () => {
    const { container } = render(<Sample sentence="4 to 12 digits" />);
    expect(container.querySelector('code')?.textContent).toBe('4 to 12 digits');
  });

  it('isolates a field placeholder the same way', () => {
    const { container } = render(<Sample sentence="Done." placeholder="4 to 12 digits" />);
    expect(container.querySelector('input')?.placeholder).toBe(`${LRI}4 to 12 digits${PDI}`);
  });

  it('isolates what React writes after the first render', async () => {
    const { container, rerender } = render(<Sample sentence="Done." />);
    rerender(<Sample sentence="Saved 3 rooms." />);
    await waitFor(() => expect(container.querySelector('h2')?.textContent).toBe(`${LRI}Saved 3 rooms.${PDI}`));
  });

  it('does nothing at all on a left-to-right page', () => {
    document.documentElement.setAttribute('dir', 'ltr');
    const { container } = render(<Sample sentence="Everything's working." placeholder="4 to 12 digits" />);
    expect(container.querySelector('h2')?.textContent).toBe("Everything's working.");
    expect(container.querySelector('input')?.placeholder).toBe('4 to 12 digits');
  });
});
