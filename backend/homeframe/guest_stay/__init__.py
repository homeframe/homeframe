"""Guest staying over (#410): a room's lights left alone while someone sleeps there.

- `service.py` — which rooms offer it, each room's stay (on, until when), the
  one timer that ends a stay at its time, and what the screens, phones and
  Home Assistant are told.
- `hold.py` — the one question every automatic light path asks: which of
  these lights may Homeframe turn on by itself now?

Opt-in (`guest_staying`, features/registry.yaml): with the feature off no room
is held and nothing is shown.
"""
