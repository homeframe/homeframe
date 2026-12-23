"""Sports (#306): the household's teams, their games, and the board's tile.

- `leagues`: the leagues a team can be picked from, with ESPN's paths.
- `espn`: the built-in source, ESPN's public site API (unofficial: no key, no
  promise it stays as it is), read and turned into one shape of game.
- `teamtracker`: the first source, Home Assistant's TeamTracker sensors (HACS).
- `service`: the household's teams and the one shared poller every screen asks.
"""
