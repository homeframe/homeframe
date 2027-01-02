"""Game packages (#355, docs/GAME-PACKAGES.md): games other people wrote.

A package is a manifest and two scripts (`screen.js`, `phone.js`) an admin
adds from a file. Its code is treated as hostile, and runs in one place only:
a worker in the custom tiles' sandbox (tiles/frame.py), on the shared screen
that hosts the game. It never runs on this server and never on a phone. Both
scripts draw by describing trees of plain data (tiles/assets/tree.js); a
phone is sent its own tree, through this server, and draws it in the same
sandboxed frame with no script of the package's and no worker at all. A press
on a phone comes back as the id of a control that phone was shown.

  manifest.py   the manifest format and its checks
  package.py    a package file (zip), its content hash, export
  store.py      the packages added here, on disk
  frame.py      the sandboxed frame: the one that runs a game, the one that draws
  rules.py      a round on this server: seats, each phone's tree, presses,
                scores, and the limits on every message
"""

#: The switch (features/registry.yaml). Games itself (`party_games`) must be on too.
FEATURE = "game_packages"
#: How a package's game is called among the games (sessions.py): `pkg:<id>`.
PREFIX = "pkg:"
