# Games people write

A **game package** is a game somebody else wrote: a manifest and two scripts, in one file an admin adds. It plays like the built-in [Games](help/party-games.md): a shared screen shows it, and phones join by scanning a code and become the controllers.

It is also other people's code in your house, and the phones that join have no account. So the rule is the one [custom tiles](CUSTOM-TILES.md) start from: **a game package is treated as hostile.** It runs in the same sandbox as a custom tile, with no page, no network and nothing of the house. All it can do is describe what the shared screen and each phone show, hear which button was pressed, and keep a score. It doesn't learn the players' names, and it can never pay chore points or TV time.

Games people made are **off until you switch them on** (Features → Games people made, with Games on too), and beta. Using one is described in the [help article](help/game-packages.md). This page is for authors, and for anyone who wants to know [what the sandbox does and does not defend](#threat-model).

## Start from the example

[`examples/games/only-one/`](../examples/games/only-one) is a whole game in about 200 lines: everyone secretly picks a number from 1 to 5, and scores it only if nobody else did.

1. Copy the folder and change `id`, `name` and `author` in `manifest.json`.
2. Pack it: `python3 scripts/pack-tile.py examples/games/only-one`. This writes `only-one-1.0.0.hfgame` and prints its fingerprint.
3. In the admin: **Household → Chores → Games people made → Add a game from a file…** The admin shows what the file is before anything is kept.
4. Open **Games** on a wall screen or in a browser (Chrome, Edge or Firefox), and pick it.

To change it, raise `version`, pack it and add it again: it takes the place of the one before.

## The file

A `.hfgame` file is a zip with exactly these three files at its top and nothing else. Any other name, a folder, a path, a name twice or a missing file, and it is refused.

| File | What | At most |
| --- | --- | --- |
| `manifest.json` | what the game is | 16 KB |
| `screen.js` | the game: its rules and the shared screen | 128 KB |
| `phone.js` | what a phone shows | 64 KB |

The zip is at most 256 KB, and a house keeps up to 40 games. There are no pictures, fonts, styles or HTML: a game draws with the [tree](CUSTOM-TILES.md#the-tree) a tile draws with.

### The manifest

| Field | |
| --- | --- |
| `schema` | `homeframe-game/v1` |
| `id` | lowercase letters, digits and `-`, 3 to 40 characters. It stays the same between versions |
| `name` | up to 40 characters |
| `version` | `1.0.0` |
| `api` | `1` |
| `description` | up to 280 characters |
| `author`, `license` | up to 80 and 40 characters |
| `min_players`, `max_players` | 1 to 8 |
| `languages` | the languages the game's own words are in, such as `["en", "de"]`. An admin sees whether the house's language is among them |
| `changes` | what is new in this version, up to 280 characters. An admin reads it before updating |
| `translations` | `{ "de": { "name": …, "description": …, "changes": … } }` |

A field that is not in this list is refused. There is none to ask for anything with: no entities, no permissions, no payout.

## Writing a game

Both scripts run **together in one worker on the shared screen**: `screen.js` first, then `phone.js`, in one scope. **Nothing of yours runs on a phone.** `phone.js` describes what each phone shows, and Homeframe sends that phone its own tree and draws it there. A secret you show one seat reaches that seat's phone and no other.

You have two objects. `homeframe` is the [tile API](CUSTOM-TILES.md): `homeframe.render(tree)` draws the shared screen, and `homeframe.on(id, fn)` hears its buttons. (`homeframe.call` always fails: a game has nothing to call.) `game` is the rest:

| | |
| --- | --- |
| `game.start(fn)` | `fn({ seats, locale, saved })`, once, when the round starts. `saved` is `null`, or what you last saved if the screen had to start again in the middle |
| `game.seats()` | who is playing: `[{ id: 'p1', here: true }, …]`. `here` is false while that phone is asleep |
| `game.onSeats(fn)` | somebody joined, left, woke or went to sleep |
| `game.phone(fn)` | `fn(seat, state)` returns the tree for that seat's phone, or `null` for none |
| `game.tell(seat, state)` | gives a seat its state and draws its phone again |
| `game.onInput(fn)` | `fn(seat, id, value)`: a control on that seat's phone was used |
| `game.score(seat, points)` | a whole number, up to a million either way |
| `game.save(data)` | up to 8,000 characters of plain data, to go on from if the screen starts again |
| `game.over()` | the round is over: Homeframe shows the scores |

The name `game` is taken: don't declare a variable of that name at the top of a script.

**Names.** You know a player as `p1`, `p2` and nothing else. Write `{{p1}}` in any text and Homeframe puts that player's name there, in the page, where your code can't read it. A seat's number is never given to somebody else in the same round.

**Inputs.** A press reaches you only if that phone was last sent a control with that id, switched on, and the value is one it can have. So read `seat` and `id` as true, but still check that the press makes sense now: a player may press twice before your next tree arrives.

**No typing and no drawing.** There is no text field: a made-up game must not be able to ask a guest for a password. There is no picture or canvas either.

**Phones asleep.** Don't wait for a seat that isn't `here`. The screen's own **Finish now** always ends a round.

**Language.** `locale` is the screen's language, such as `en-US`. Words in your game are yours to translate, as the example does.

### Limits

| | |
| --- | --- |
| A tree | 64 nodes, 6 levels, 12 children to a node; a phone's tree up to 8,000 characters |
| What a game sends | 120 messages in 10 seconds. `game` gathers what you say and sends it at most 5 times a second |
| What a phone sends | 60 presses in 10 seconds; the rest are dropped |
| Time | a loop that doesn't yield for 3 seconds ends the game, and so does being busy more than half the time |

A game that goes over a limit, or sends something that isn't in this page, is **stopped**: everyone is back in the lobby, and the admin sees why next to the game.

### Where a game runs

On a shared screen in Chrome, Edge, Firefox or another browser built on Chromium: a wall screen, or a computer. Any phone's browser can join, iPhones included, because nothing of the game runs there.

**It can't run on a TV (Homeframe for TV), in the tablet app, in Safari, or on a screen too slow for custom tiles.** In the first three a page's hint can open a connection past the sandbox's policy, so custom tiles are off there too ([why](CUSTOM-TILES.md#threat-model)). On such a screen the game is grayed out and says so.

## Sharing a game

Send the file to somebody, or send it to the [community gallery](SUBMIT-TO-GALLERY.md#a-game) as a pull request. A maintainer reads the code, plays it and signs the exact file. With the Community gallery on, an admin then finds it under **Household → Chores → Games people made → Find games in the gallery**.

- **Reviewed and signed** means the signature on exactly this file checks out now. Homeframe checks it before it lists the game, again on the downloaded file before the admin sees what it is, and again each time it says so. A tile's signature never counts for a game.
- **From a file** is any other game, and the admin is told nobody reviewed it. The same game added from a file is "from a file".
- **An update is offered, never added by itself.** The admin sees what the author says is new and what changed: players, languages, size. A file can take a reviewed game's place, and the admin is told it is no longer a reviewed one.
- **A withdrawn game** is no longer played, listed, exported or backed up on any Homeframe that has opened the gallery since, a round being played ends, and the same file can't be added again. The admin sees **Withdrawn** and why, and can remove it or add a fixed version. Homeframe asks the gallery nothing until an admin opens it, so a house that never does never hears of it.

## The protocol

Every message is checked where it arrives: by the keeper on a thread of its own, by the frame's page, and by the server.

| From | To | Message |
| --- | --- | --- |
| screen's page | game | `init` (with `seats` and `saved`), `seats`, `input` (`seat`, `id`, `value`) |
| game | server, through the frame and the screen | `game`: `phones` (seat → tree or `null`), `scores` (seat → whole number), `save`, `over` |
| server | a phone | its own tree |
| phone | server | the `id` and `value` of a control; the seat is the one its own token holds |

The server takes `game` only from the one connection that runs the round, and only for that round.

## Threat model

**The trust boundary:** everything in a package, and every message from it or from a phone, is hostile. What is trusted is Homeframe's own code around the worker (the keeper, the frame's page, the screen's page and the server) and the browser's worker, sandbox and policy on the screen that hosts the game.

| Attack | Defense |
| --- | --- |
| Reach the network, the house or its API | The worker inherits the tiles' policy, `default-src 'none'`: no request leaves. There is no message that asks the house anything. Tested in a browser with the API's own removals switched off. |
| Get out of the frame, on the screen or a phone | The game has no page. Its frame has an opaque origin. A phone's frame holds no code of the game's and its policy allows no worker. Tested, a phone's frame in WebKit too. |
| Read another player's view | A tree goes to its own seat's socket only. Tested over the real socket. |
| Press as somebody else, or press what isn't there | The seat comes from the player's token, never from the message, and the id must be one that phone was last shown. Tested. |
| A phone speaking as the game | Only the connection that runs the round may: a screen's, never a player's. Tested. |
| Another frame's messages | Each frame talks down a port of its own. A window message counts only from that frame's own window, and a frame that uses it for anything else is stopped. Tested. |
| Learn who is playing | A game gets seat numbers. Names are written in after its text has left it. Tested. |
| Pay points or TV time | There is no message, no manifest field and no code path for it: the server never asks a package what to pay. Tested. |
| Flood, oversize, or freeze a screen | Limits above, held on the keeper's thread, in the page and on the server. Tested. |
| A hostile file | Exact names only, nothing unpacked by name, sizes held while reading, and only the file whose fingerprint the admin saw is added. Tested. |
| A gallery that serves something else | The maintainers' signature covers the game's id, version and fingerprint, and is checked on the downloaded bytes. The key is in Homeframe, not in the gallery. A card that says other players or languages than the signed file is refused. Tested. |
| A made-up withdrawal, to switch a house's games off | A withdrawal counts only with the maintainers' signature on it, made for games. Tested. |

**What is not covered:**

- **A game chooses what it shows.** It can show rude or misleading words on the shared screen and the phones while it is played. It has no text field, but it could draw a keypad out of buttons and ask for a code. What is pressed can't leave the house; the game could show it on the shared screen. Nobody should enter a real PIN in a game.
- **Nobody reviewed a file.** Only a game marked **Reviewed and signed** was read and played by a maintainer, and that is a second pair of eyes, not a promise. A file is as good as where you got it. The fingerprint tells you whether two files are the same, not whether a game is nice.
- **A game can waste the hosting screen's processor and memory** up to the limits, as [a tile can](CUSTOM-TILES.md#threat-model).
- **The game sees every press and every seat's secrets.** It is the referee. It can cheat.
- **The screen that hosts a game can read its script**, so can anyone signed in on that screen. Don't put a secret in a game.
- **Two hostile programs on one device could signal each other** through how busy it is, as with tiles.
- **Browser bugs.** The worker, the sandbox and the policy are the browser's. Keep the hosting screen's browser up to date.

Found a way through? Please report it privately: [Security](security.md).

## Backups

The games you add are in Homeframe's [backup file](BACKUP-AND-RESTORE.md). A restore reads each one the way an import does and adds it only if its fingerprint is still the one in the backup, so an edited backup can't bring in a game an import would refuse. A reviewed game comes back as reviewed only if its signature still checks out. **Export…** next to a game saves its file by itself.

## Where the code is

| What | Where |
| --- | --- |
| The manifest, the file, the store | `backend/homeframe/games/packages/manifest.py`, `package.py`, `store.py` |
| The gallery: its check, the signature, the routes | `backend/homeframe/packages/gallery.py`, `backend/homeframe/tiles/signing.py`, `withdrawn.py`, `backend/homeframe/api/gallery.py` |
| The two frames | `backend/homeframe/games/packages/frame.py`, on `backend/homeframe/tiles/frame.py` |
| A round's rules and limits on the server | `backend/homeframe/games/packages/rules.py` |
| The `game` API and the message check | `backend/homeframe/games/packages/assets/` |
| The screen's and the phone's side | `frontend/src/core/sandbox-frame.js`, `game-frame.js`, `frontend/src/pages/games/packaged.js` |
| The admin | `frontend/admin/components/chores/GamePackages.tsx`, `GameReview.tsx`, `frontend/admin/components/gallery/CommunityGallery.tsx` |
| Tests | `backend/tests/unit/test_game_packages.py`, `test_game_signing.py`, `backend/tests/integration/test_game_packages_api.py`, `test_gallery_games_api.py`, `frontend/src/core/game-frame.test.js`, `frontend/e2e/game-packages-sandbox.spec.mjs` (CI step `tiles-sandbox`) |
