# Submit to the gallery

The [Gallery](gallery/index.md) is boards, themes, [custom tiles](#a-custom-tile) and [games](#a-game) that Homeframe people made and shared. Anyone can add one. This page covers how to export yours, make its preview picture, check it, and send it in.

Every entry is one folder in the repository's `gallery/` folder:

```text
gallery/
  kitchen-counter/
    gallery.json               what it is: title, author, screens, what it needs, license
    kitchen-counter.homeframe  the board or theme, exactly as Homeframe exports it
    preview.webp               one picture of it (PNG, WebP or JPEG)
```

When your entry is merged, the docs site publishes it on its next build. Every Homeframe with the Community gallery switched on then lists it under **Design → Gallery**.

## 1. Export your board or theme

**A board:** open **Design → Templates**, find the template (or a room's board), and choose **Share…**. Fill in the name and description, then choose **Export for the gallery**.

**A theme:** open **Design → Themes**, open your custom theme, and choose **Share…**, then **Export for the gallery**. Built-in themes can't be submitted as they are. Choose **Customize** first and make it your own.

Either way you get a zip with one folder: `<id>/gallery.json`, a stub to finish, and `<id>/<id>.homeframe`. Unzip it into `gallery/` in your fork of the repository.

The file is private by construction. A board holds tile kinds, the roles a household fills with its own devices, scene words and settings. A theme holds colors and choices from closed lists. Neither can hold entity ids, room names, people, addresses or photos. The words you typed (name, description, author) are the only free text, so check them.

## 2. Finish gallery.json

```json
{
  "format": "homeframe-gallery/v1",
  "id": "kitchen-counter",
  "kind": "board",
  "title": "Kitchen counter",
  "author": "your-github-handle",
  "description": "One or two sentences: what it is for and what makes it good.",
  "devices": ["tablet", "wall"],
  "requires": ["home_assistant", "ha_helpers", "media_players"],
  "license": "CC0-1.0",
  "package": "kitchen-counter.homeframe",
  "preview": "preview.webp",
  "preview_alt": "A kitchen tablet: the time, the weather and the next event over timer and light tiles.",
  "demo": {"device": "tablet", "room": "kitchen", "theme": "linen", "phase": "day"},
  "based_on": null
}
```

- **id** is the folder's name: lowercase letters, digits and dashes.
- **author** is your GitHub handle, without the @.
- **devices** are the screens it suits: `wall`, `tablet`, `phone`, `tv`, `eink`.
- **requires** lists what it needs, by the ids in Homeframe's [feature registry](../backend/homeframe/features/registry.yaml) (`dependencies`): `home_assistant`, `media_players`, `covers`, `climate`, `frigate` and so on. Leave it empty when it works without Home Assistant.
- **license** is `CC0-1.0` or `CC-BY-4.0`, and it must be the same as the license inside the `.homeframe` file.
- **preview_alt** describes the picture for people who can't see it.
- **demo** opens the [live demo](DEMO.md) on the screen closest to your entry: `device` (`wall`, `tablet`, `phone`, `tv`), and optionally `room` (`living_room`, `kitchen`, `hall`, `bedroom`, `office`), `theme` (a built-in theme's id), `phase` (`day`, `evening`, `night`) and `solo` (`true`: the house without Home Assistant). Use `null` when the demo has nothing close, as with e-ink.
- **based_on** (themes only) is the built-in theme yours starts from, if any. The demo shows that one, and the Gallery page says so.

Plain text only, everywhere: no web addresses, no markup.

## 3. Make the preview

The preview must show demo data, never your own home: no family names, no photos of your rooms, no calendar of yours.

1. Run the demo house on your computer ([Try the demo](DEMO.md)). It has a family, rooms and devices made up for exactly this.
2. Import your `.homeframe` file there (**Design → Templates → Import a file…**) and put it on a screen, or wear your theme.
3. Take a screenshot of the screen itself, at its own size, without the browser around it.
4. Make it fit the rules (this resizes it and drops all metadata, a photo's location among it):

   ```sh
   cd backend
   python -m homeframe.packages.gallery preview ~/Desktop/screenshot.png ../gallery/<id>/preview.webp
   ```

The rules: PNG, WebP or JPEG; the longest edge 800 to 1600 pixels and the shortest at least 400; at most 400 KB; no metadata.

## 4. Check it

From `backend/`, with its requirements installed (`pip install -r requirements.lock`):

```sh
python -m homeframe.packages.gallery check ../gallery/<id>
```

This runs your file through the same strict reader every Homeframe server uses when it imports a file. It also looks for anything personal (email addresses, phone numbers, network addresses, Home Assistant entity ids, street addresses, keys), checks the preview and the license, and says exactly what to fix. The same check runs on your pull request.

## 5. Send it in

Open a pull request with your folder, using the gallery template: add `?template=gallery.md` to the address of the "Open a pull request" page, or pick it from the list. It asks you to confirm the rules below.

No GitHub fork? Open an issue with the **Submit to the gallery** form instead and attach the zip and the picture. A maintainer opens the pull request for you.

## A custom tile

A [custom tile](CUSTOM-TILES.md) is code that runs on other people's walls, so it goes in a little differently, and a maintainer reads every line before it is published.

```text
gallery/
  porch-glow/
    gallery.json         "kind": "tile", "package": "porch-glow.hftile"
    porch-glow.hftile    the file, as scripts/pack-tile.py makes it
    preview.webp         the tile on a demo board
    source/
      manifest.json      exactly what the .hftile holds
      tile.js
```

- **id** is the tile's own id (its manifest's `id`), and the folder's name.
- **license** is the manifest's license: `MIT`, `Apache-2.0` or `CC0-1.0`.
- **demo** and **based_on** are `null`.
- `source/` holds the same two files the `.hftile` holds, byte for byte, so the review reads the code itself. Pack the file from that folder: `python3 scripts/pack-tile.py gallery/porch-glow/source gallery/porch-glow` and rename it to `porch-glow.hftile`.
- The code is readable: no minified or generated code without what it was made from. The manifest asks for the least the tile needs.

The check says "not signed yet" until a maintainer has reviewed it; that is expected. After review, a maintainer signs it offline (`python -m homeframe.tiles.signing sign KEYFILE gallery/<id>`, which adds `signature.json`) and the check passes. Any change to the tile after that, a new version included, needs a new review and a new signature. Homeframe shows a tile from the gallery only when that signature checks out.

To withdraw a published tile, a maintainer adds a signed withdrawal of its fingerprint to `gallery/revoked-tiles.json` with a reason (`security`, `broken` or `withdrawn`): `python -m homeframe.tiles.signing revoke KEYFILE FINGERPRINT REASON`. Homeframe ignores a withdrawal without a good signature. Every Homeframe that opens its Gallery afterward stops running it.

## A game

A [game somebody wrote](GAME-PACKAGES.md) is code too, and children play it. It goes in as its source, like a tile, and a maintainer reads and plays it before it is published.

```text
gallery/
  only-one/
    gallery.json         "kind": "game", "package": "only-one.hfgame"
    only-one.hfgame      the file, as scripts/pack-tile.py makes it
    preview.webp         a round being played in the demo house
    source/
      manifest.json      exactly what the .hfgame holds
      screen.js
      phone.js
```

[`gallery/only-one/`](../gallery/only-one) is a whole one to copy from.

- **id** is the game's own id (its manifest's `id`), and the folder's name.
- **license** is the manifest's license: `MIT`, `Apache-2.0` or `CC0-1.0`.
- **devices** is `["wall", "phone"]`, or `["wall"]`. **requires** is empty. **demo** and **based_on** are `null`.
- The manifest names its `author`, has a `description`, and lists the `languages` the game's own words are in. Say what is new in `changes` when you send a new version, and raise `version`.
- `source/` holds the same three files the `.hfgame` holds, byte for byte. Pack it from that folder: `python3 scripts/pack-tile.py gallery/only-one/source gallery/only-one`, and rename the file to `only-one.hfgame`.
- The code is readable: no minified or generated code, no line longer than 400 characters.
- The picture follows [the same rules](#3-make-the-preview) as any other: made-up players, the demo house.

The check on your pull request never runs the game. It reads the file the way a Homeframe server does (names, sizes, the manifest), compares it with `source/`, and looks through the code for anything a game has no use for: a request to the network, a web address, loading more code, hidden characters, an email address. It then says `wait`: the entry is sound, and is left out of the published gallery until a maintainer has reviewed and signed it.

### What a game must be

- **Fine for a child of any age in the room.** No violence, no gambling or betting (made-up money included), nothing sexual, no frightening pictures in words, no insults.
- **No ads, no tracking, no selling.** No mention of a product, a shop, a channel or another app.
- **No personal questions.** It never asks for a name, an age, a school, a place, a secret or a code, with buttons either.
- **Your own game.** The rules of a traditional game are free to use; the name, words, pictures and look of somebody's product are not. No trademark in the name or the words, and no copy of a game that is sold.

### For the reviewer

Read `source/`, not only the check's answer, and play a whole round with two phones in the demo house. Every line has to hold:

- [ ] **Children:** nothing from the list above: violence, gambling, ads, tracking, personal questions. Read every string in both scripts and the manifest, in every language you can; ask somebody for the others.
- [ ] **Trademarks:** the name and the words are nobody's product. Search for the name.
- [ ] **Copied games:** it isn't a game somebody sells under another name, and its words (questions, prompts) aren't taken from one.
- [ ] **Author and license:** the author is who sent the pull request, and the license is one of the three.
- [ ] **The code is readable and does what the description says.** Nothing is built from pieces to hide it, no rule changes by date or by who is playing, no keypad asks for a code.
- [ ] **It plays well:** a phone that falls asleep or leaves doesn't block the round, the round ends, and two to the most players fit on the screen.
- [ ] **Its words** are in the languages `languages` says.
- [ ] **The picture** shows this game, with made-up players.
- [ ] **An update:** the version is higher, `changes` says what is new, and you read the difference from the signed one.

### Signing and withdrawing one

Only a maintainer who holds the project's signing key does this, offline, on the exact files that were reviewed. The key is the one custom tiles are signed with; it is never in the repository or in CI. From `backend/`:

```sh
python -m homeframe.tiles.signing sign KEYFILE ../gallery/<id>     # writes signature.json
python -m homeframe.tiles.signing verify ../gallery/<id>
python -m homeframe.packages.gallery check ../gallery/<id>        # "ok", no longer "wait"
```

Commit `signature.json`. The docs site publishes the game on its next build. A change to the game after that needs a new review and a new signature.

To withdraw a published game: `python -m homeframe.tiles.signing revoke --game KEYFILE FINGERPRINT REASON`, with `security`, `broken` or `withdrawn` as the reason. It adds a signed line to `gallery/revoked-games.json`. Commit it, and take the entry's folder out or put a fixed version in its place. Every Homeframe that opens its Gallery afterward stops playing that exact file for good and says why.

## The rules

- **No personal data, of any kind.** Not in the words, not in the picture: no names of people, no room or street names from a real home, no addresses, entity ids, network addresses, account names or photos of a real home.
- **Your own work, under a free license.** CC0 1.0 (anyone may use it for anything, no credit needed) or CC BY 4.0 (anyone may use it, with credit to you); for a custom tile or a game, MIT, Apache 2.0 or CC0. Themes and boards that start from Homeframe's own are fine: those are free to remix.
- **Works on a current Homeframe.** The check refuses a file the server would refuse.
- **No imitations.** No brand's name, logo or look passed off as theirs.
- **Useful to others.** A board for a kind of room or screen, a theme with a point of view. Not a copy of a built-in one under a new name.

## Review

A maintainer reviews each submission. They look at the picture and the words for anything personal, try the file in the demo house, check that the title and description say what it is, and that contrast passes for a theme (Homeframe checks every theme's text against its background). They may suggest changes in the pull request.

After the merge the docs site publishes the entry on its next build, usually within minutes. Fixes and new releases of an entry go through the same pull request route; raise the `release` in a board file when you change it.
