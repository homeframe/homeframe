/**
 * The flip clock (#308): each digit on a card of its own, and a card turns
 * down when its digit changes. One CSS transition per changed card, started
 * from the minute's one repaint: no frame loop, and none at all where the
 * screen asks for reduced motion (the stylesheet drops the transition).
 */

import { el, setText } from '../../core/dom.js';
import { timeParts } from './common.js';

export function build() {
  const cards = el('div', { class: 'hd-cface__cards' });
  const period = el('span', { class: 'hd-cface__period' });
  const node = el('div', {
    class: 'hd-cface hd-cface--flip',
    children: [el('div', { class: 'hd-cface__time', children: [cards, period] })],
  });
  let shown = '';
  return {
    node,
    paint(now) {
      const time = timeParts(now);
      setText(period, time.period);
      const next = time.digits;
      if (next.length !== shown.length) {
        // A new shape (9:59 to 10:00, or the first paint): built afresh, no turn.
        cards.replaceChildren(...[...next].map((char) => card(char)));
      } else {
        [...next].forEach((char, at) => {
          if (char === shown[at]) return;
          const turned = cards.children[at];
          setText(turned, char);
          turn(turned);
        });
      }
      shown = next;
    },
    turning: cards,
  };
}

function card(char) {
  return el('span', {
    class: /\d/.test(char) ? 'hd-cface__card' : 'hd-cface__sep',
    text: char,
  });
}

/** Start the card's turn: shown folded, then let it fall to flat on its transition. */
function turn(node) {
  node.classList.add('is-turning');
  // The folded state has to be drawn once before it is let go, or there is no
  // change for the transition to run on. One layout read a minute.
  void node.offsetWidth;
  node.classList.remove('is-turning');
}
