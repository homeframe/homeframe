/**
 * English on a right-to-left admin page.
 *
 * The admin still says much of what it says in English, written into the
 * component rather than held in a catalog: a heading, a table cell, a hint, a
 * field's placeholder. core/i18n.js isolates a catalog's English (t() wraps a
 * sentence no catalog holds in LEFT-TO-RIGHT ISOLATE ... POP DIRECTIONAL
 * ISOLATE) and core/dom.js does the same for the runtime's boards (pageText,
 * watchPageText). React keeps its own text, so neither of them reaches the
 * admin: without it a right-to-left page moves an English sentence's leading
 * number and its trailing full stop to the wrong end — the PIN placeholder
 * "4 to 12 digits" reads "to 12 digits 4", and "Everything's working." starts
 * with its full stop.
 *
 * So the admin gets the same treatment at its own boundary: pageText() over
 * the rendered tree, and again whenever React re-renders a node. Isolation
 * only, no words changed. It does nothing on a left-to-right page, and it goes
 * quiet by itself as sentences move into catalogs, because pageText() leaves
 * text that already carries direction marks alone (which is what t() returns
 * for a translated sentence, and for an English one it has isolated already).
 */
import { useEffect } from 'react';
import { pageText } from '../../src/core/dom.js';

/**
 * Elements whose text is not the page's own words: a script, a style, a
 * field's own text, and — in the admin, unlike a board — anything a person
 * copies out of the page. An API token, a command, a config snippet must not
 * arrive in a clipboard carrying invisible direction marks.
 */
const NOT_PAGE_TEXT = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'TITLE', 'NOSCRIPT', 'CODE', 'PRE', 'KBD', 'SAMP']);

/** `text` as the page should hold it, when it is English on a right-to-left page. */
function isolateText(node: Text): void {
  const parent = node.parentElement;
  if (!parent || NOT_PAGE_TEXT.has(parent.tagName)) return;
  const was = node.nodeValue ?? '';
  const now = pageText(was);
  if (now !== was) node.nodeValue = now;
}

/** A field's placeholder is a sentence too ("4 to 12 digits"), and it moves the same way. */
function isolatePlaceholders(element: Element): void {
  if (element.hasAttribute('placeholder')) isolatePlaceholder(element);
  for (const field of element.querySelectorAll('[placeholder]')) isolatePlaceholder(field);
}

function isolatePlaceholder(element: Element): void {
  const field = element as HTMLInputElement;
  const was = typeof field.placeholder === 'string' ? field.placeholder : '';
  if (!was) return;
  const now = pageText(was);
  if (now !== was) field.placeholder = now;
}

function isolateTree(node: Node): void {
  if (node.nodeType === Node.TEXT_NODE) {
    isolateText(node as Text);
    return;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return;
  const element = node as Element;
  if (NOT_PAGE_TEXT.has(element.tagName)) return;
  isolatePlaceholders(element);
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  for (let text = walker.nextNode(); text; text = walker.nextNode()) isolateText(text as Text);
}

/**
 * Keep the admin's English isolated while `dir` is right to left. `root` is the
 * element to watch; the admin's own root by default.
 */
export function usePageTextIsolation(dir: 'ltr' | 'rtl', root?: HTMLElement | null): void {
  useEffect(() => {
    if (dir !== 'rtl' || typeof MutationObserver === 'undefined' || typeof document === 'undefined') return;
    const target = root ?? document.getElementById('admin-root') ?? document.body;
    if (!target) return;
    const observer = new MutationObserver((records) => {
      for (const record of records) {
        if (record.type === 'characterData') isolateText(record.target as Text);
        else if (record.type === 'attributes') isolatePlaceholder(record.target as Element);
        else for (const node of record.addedNodes) isolateTree(node);
      }
    });
    // Our own placeholder write is a mutation too: pageText() is idempotent, so
    // the next pass finds it already isolated and writes nothing.
    observer.observe(target, {
      subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['placeholder'],
    });
    isolateTree(target);
    return () => observer.disconnect();
  }, [dir, root]);
}
