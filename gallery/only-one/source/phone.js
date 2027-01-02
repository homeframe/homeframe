/* Only one: what one phone shows. It is drawn from what game.tell(seat, state)
 * gave that seat, and goes to that seat's phone alone. */
game.phone(function (seat, state) {
  if (!state) return null;
  if (state.shown) {
    var said = !state.pick ? words.none : say(state.won ? 'won' : 'lost', { n: state.pick });
    return { type: 'text', text: said, size: 'xl', weight: 'bold', tone: state.won ? 'good' : 'text' };
  }
  if (state.pick) {
    return {
      type: 'column', gap: 's', children: [
        { type: 'text', text: say('yours', { n: state.pick }), size: 'xl', weight: 'bold' },
        { type: 'text', text: words.wait, tone: 'muted' }
      ]
    };
  }
  return {
    type: 'column', gap: 'm', children: [
      { type: 'text', text: words.ask, size: 'l', weight: 'bold' },
      {
        type: 'column', gap: 's', children: [1, 2, 3, 4, 5].map(function (n) {
          return { type: 'button', id: 'pick-' + n, label: String(n), variant: 'outline' };
        })
      }
    ]
  };
});
