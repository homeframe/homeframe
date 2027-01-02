# Boards

A **board** is what a screen shows: a room's window, with the time and the day at the top and the room's tiles at the foot, over the household's photos. Every wall, tablet and phone runs one; a TV runs Homeframe for TV, and an e-ink display draws a picture of its room's board.

This page is how a board is made, how it is laid out on each kind of screen, how a household arranges it, and how a change reaches the screens.

## Made from the room

A board is generated, never drawn by hand from nothing:

- **Starter boards** (`backend/homeframe/core/starter.py`). A room with no board gets the board its kind of room wants, from what Home Assistant has in its area: a kitchen leads with timers, a bedroom is a bedside clock, a living room turns into what is playing. Every board carries the house: the weather, the next events, who is home, the doors (shown, never commanded).
- **Tiles & scenes** (Rooms → a room, `backend/homeframe/api/window.py`). Up to 24 tiles, six to a page, picked from the room's candidates (lights, blinds, speaker or TV, climate, fans, timers, cameras, robot vacuums, the house's energy) or any device from the list (`device:<entity>`, below), named and ordered, plus the room's scenes.

Both build the same thing, through `compose_board`: one page, one `window` widget, whose `config.tiles` are the room's tiles. A republish keeps what the generator cannot know (the board's theme, its idle screen, its night, a tile's hand-chosen lights), and a starter board is made again only while nobody has changed it.

## Laid out by the screen

The runtime (`frontend/src/pages/window.js`, `window-tiles.js`, styles in `frontend/runtime/css/pages/window.css`) lays the tiles out for the glass it is on. Nothing is positioned by hand:

| Screen | The tiles |
| --- | --- |
| A wall, landscape | One row across the foot, equal widths |
| A tablet or wall upright | Two to a row under the time |
| A tablet off its dock | A house remote: its own tiles, two to a row |
| A phone-sized glass (the tablet app on a phone, #89) | Two to a row in a page that scrolls; an odd one out takes the row |
| A person's phone | The phone face: sections (rooms, climate, Quick tiles, cameras), the tiles that have no section of their own in Quick |
| A theme with its own layout (hero, grid, dense, roomy) | The theme's grid |

So one board works on a phone and on a wall.

## Tiles for any device

**Add a device** (Tiles & scenes) picks any entity from a list that opens on the room's own area. The tile kind comes from what the entity is: `kindsFor` (`frontend/src/core/device-tiles.js`) and `kinds_for` (`backend/homeframe/core/device_tiles.py`), both tested against `backend/tests/fixtures/device_tile_cases.json`. The sensible kind comes first, and the admin offers the others:

| Kind | From | On the glass | A tap |
| --- | --- | --- | --- |
| `sensor` | `sensor` (a number and unit, or words), `binary_sensor`, the state helpers | the reading; a binary sensor in words by its class | its sheet |
| `switch` | `switch`, `input_boolean` | On / Off, lit when on | toggles |
| `lock` | `lock` | Locked / Unlocked | the Doors sheet's line (unlock on a second tap) |
| `power` | a `sensor` in W or kW | the watts now | its sheet |
| `appliance` | a running `binary_sensor`, a `sensor` of words, a power `sensor` | Running, then **Done** | Done: seen (quiet again); else its sheet |
| `vacuum` | `vacuum` | its state | Start, Pause, Dock (`window-device-sheets.js`) |
| `alarm` | `alarm_control_panel` | its state | the keypad (`window-device-sheets.js`) |
| `energy` | the house (HA's energy dashboard) | today's kWh and cost | today and this week |

A pick is `{"key": "device:<entity>", "kind": ...}`. The server refuses an entity Home Assistant does not have, one that makes no tile, and a kind that does not suit it. A board's device tile comes back on the next read under the same key, with its kinds.

**Quiet until it matters**: a tile's value can carry `attention` (`is-attention` on the tile). Only an appliance done, a lock unlocked, open or jammed, an alarm triggered or pending, a leak, smoke or fault sensor on, or a vacuum's error set it. **Done** comes from `appliancePhase`: a binary sensor's `last_changed`, a sensor's words, or for a plug's power the screen's own memory (above 5 W is running, and three minutes low after that is done). It lasts three hours, or until the tile is tapped.

**Permissions**: nothing new. The entities are on the board, so they are in its control scope. A Kid or Guest screen's board leaves off a tile for a lock or the alarm (`permissions/service.py board_for`), and the socket refuses the call anyway (`api/panel_ws/services.py`). The alarm's code goes to Home Assistant in the call's `code` and is not kept.

## Pages

A board's tiles are pages of a row (`paginate`, `frontend/src/core/arrange.js` and `backend/homeframe/core/arrange.py`, tested against the `pages` cases in `arrange_cases.json`). Each page holds `WALL_ROW` (6) tiles, and a board has at most `MAX_PAGES` (4). A tile the arrangement puts on a page (`arrange.tiles[key].page`, from 1) goes there, or to the next page with room. The others fill the pages in order. Empty pages are left out, so a board of six or fewer is one page, drawn as before (no dots, no gestures). A tile a rule hides keeps its place on its page: nothing moves between pages while a sensor blinks.

On a screen (`frontend/src/pages/window-pages.js`), the row shows one page. A sideways swipe across it, Page Down / Page Up, or an arrow key past the end of the row turns the page. A swipe's closing tap presses nothing. Dots under the row and a polite live region say which page is showing. The board goes back to the first page when the panel rests, or `PAGE_RETURN_MS` (a minute) after the last touch or key. Only the page on the glass is painted, so a camera on page two takes no pictures while it is out of sight. Sizes and `is-sized`, the odd-one-out mark and the rules are per page. Off the dock, the house remote's own tiles are one page. The e-ink pictures and the phone face still draw the board's tiles their own way. Homeframe for TV pages its room controls the same way, six to a page (`TilePages`, `tv-app/app/src/main/java/app/homeframe/tv/TilePages.kt`): ◀ ▶ past the end of the row turn the page, and it goes back to the first a minute after the last press or when Home is left.

## Named pages (#305)

A board can split its tiles into pages the household names (Home, Cameras, Kids, Sports), each with its own tiles, and a rail or tabs to move between them. Off by default: `Dashboard.named_pages` is `null`, left out of the record, and the board is one page as before.

```json
"named_pages": {
  "nav": "rail",
  "pages": [
    {"id": "home", "name": "Home", "icon": "home", "tiles": []},
    {"id": "cameras", "name": "Cameras", "icon": "camera", "tiles": ["camera:front_door", "camera:driveway"]}
  ]
}
```

- **Tiles by key.** A page names its tiles by key (`tileKeys`, as the arrangement does; a copy by its own key). The first page also holds every tile no page names, so a tile new to the room shows on Home. A tile two pages name is on both. A key the board no longer has is kept. Up to `MAX_NAMED_PAGES` (6) pages, names up to 24 characters, icons from a fixed list (`NamedPageIcon`); fewer than two pages is the same as none (`namedPagesOf`, `frontend/src/core/named-pages.js`).
- **Beside the tiles.** Like `arrange`, it is kept when the room's tiles are made again (`compose_board` starts from the board's settings), it publishes, versions, rolls back and duplicates with the board, and a starter board's fingerprint leaves it out, so a starter with named pages stays a starter.
- **On a screen.** `installTiles` sorts the arranged tiles onto the pages (`sortOntoPages`) and pages each one a row at a time (`paginate`), so a page with more than six tiles still swipes, and the arrangement's order, sizes, pins, hidden tiles and rules apply within each page. The rail or the tabs (`frontend/src/pages/window-page-nav.js` and its stylesheet) are a chunk of their own, fetched only by a board with named pages; until it lands the board shows Home. They are a tablist: a tap, or the arrows along it (up and down for the rail, the reading direction for tabs), Home and End. `nav: "rail"` is down the start side (the right in Arabic), narrow with the names under the icons below 1200 x 700, the names beside them above; `tabs` is a row along the foot, compact under 520 px tall. A phone-sized glass always gets tabs, held at the foot of the scrolling page. Off the dock and in media mode the nav stands aside with the dots. The screen goes back to Home when it rests (`onRest`: the screen's idle time) and after `NAMED_RETURN_MS` (five minutes) without a touch, for a screen that never rests.
- **On a phone face** (`quickCard`, `frontend/src/pages/window-phone.js`): a row of chips over the Quick grid. Home is the Quick grid less the tiles another page holds; any other page is its own tiles, every kind. A phone's own `phone.quick` list wins and shows no chips.
- **On the basic face** (`backend/homeframe/panels/basic_face.py`, `pages/basic.js`): the model's `pages` are `[{name, keys}]`, up to `MAX_SHOWN_TILES` a page; the page draws a row of buttons over the tiles and goes back to Home after five minutes untouched.
- **In a shared file** (`Layout.pages`, `backend/homeframe/packages/schema.py`; `share_pages` and `adopt_pages`, `packages/arrangement.py`): each page's name, icon and tiles by role (a copy by its shared name). A tile the file does not carry leaves its page; the page stays. An install, and a room's window made from the installed template, puts them on the importer's tiles. A file with pages asks for `PAGES_FLOOR`.
- **Not yet.** Homeframe for TV and the e-ink pictures draw the board's tiles as one set.
- **In the editor.** Design → Boards → a board → Arrange tiles → **Named pages** (`frontend/admin/components/BoardNamedPages.tsx`): add, rename, reorder and remove pages, pick each one's picture and tiles, tabs or a rail. Arrange mode's preview posts the unsaved pages with the arrangement (`named_pages` in the preview message, `frontend/src/runtime/preview-arrange.js`).

## Arranged by the household (#121)

Arrange mode (Design → Boards → a board → **Arrange tiles**, `frontend/admin/components/BoardArrange.tsx`) lets a household reorder, size (S, M, L), pin and hide tiles, give a tile a rule for when it shows, and duplicate a tile (the copy is the same tile drawn again under its own key, `arrange.copies`, with its own size, pin, place and rule). The help article is [Arranging a board](help/arranging-boards.md).

### The layer

The arrangement is `Dashboard.arrange` (`backend/homeframe/models/dashboard.py`), stored beside the board's pages, never inside the generated tiles:

```json
"arrange": {
  "order": ["camera:front_door", "light", "media:media_player.kitchen"],
  "tiles": {
    "camera:front_door": {"size": "l", "pinned": true, "when": {"after": "18:00", "before": "06:00"}},
    "timer:timer.oven": {"hidden": true},
    "light": {"size": "s", "when": {"presence": "room", "room": "kitchen", "sensors": ["binary_sensor.kitchen_occupancy"]}}
  }
}
```

- **Keys, not places.** A tile is named by what it is (`backend/homeframe/core/arrange.py` and `frontend/src/core/arrange.js`, `tile_keys` / `tileKeys`): `light` for the room's lights tile, `camera:<camera>`, `cover:group` for the room's blinds together, otherwise `<kind>:<entity>`; a second tile with the same key gets `#2`. A regeneration that reorders, relabels or adds tiles keeps the arrangement on the right ones. A key the board no longer has is kept and applies again if its tile comes back.
- **Applying it.** Pinned tiles first, then the rest, each group in `order`; a tile `order` does not name follows, in the generated order (a new light in the room appears at the end); hidden tiles are left out. Each tile then carries its `size` and `when`.
- **No layer, no change.** `arrange` is `null` on every board made before it, and `arrangeConfig` hands the runtime the very config it had: such a board is drawn exactly as before. No schema bump was needed: the field is optional and a server from before it ignores it.
- **Surviving regeneration.** `compose_board` starts a board from its own settings, `arrange` among them, so republishing Tiles & scenes keeps it. A starter board's ledger fingerprint leaves `arrange` out, so an arranged starter board still counts as a starter: it can be brought up to date, and its arrangement stays.

### One arrangement per shape (#149)

`arrange.shapes` holds a whole layer (`order`, `tiles`, `copies`) for a screen shape, `phone`, `tablet` (#240) or `tv`:

```json
"arrange": {
  "order": ["camera:front_door", "light"],
  "tiles": {"camera:front_door": {"size": "l", "pinned": true}},
  "shapes": {
    "phone": {"order": ["light", "camera:front_door"], "tiles": {"timer:timer.oven": {"hidden": true}}}
  }
}
```

- **In place of, not merged.** `resolve(arrange, shape)` (`resolveArrange` on the frontend) gives the one layer a shape draws: the shape's own where there is one, else the board's. Nothing is merged, so removing a rule or showing a hidden tile on one shape never needs a way to "undo" the board's. A shape's layer that says nothing means the tiles as generated on that shape.
- **Which shape a screen is.** `shape_of(form, device_class, glass)`: `phone` when the Homeframe app paired as a phone (`Panel.form`), the board's screen size has device class `phone`, or a browser says its glass is phone-sized; `tv` when the board's screen size has device class `tv`; `tablet` when the app paired as a tablet or the board's screen size has device class `tablet`; otherwise none, and the screen draws the board's layer. E-ink displays always draw the board's.
- **A wall's board in a phone's browser (#240).** The page adds `glass=phone` to its socket's address while its glass is phone-sized (`glassOf`, the same media query as the pocket layout, `PHONE_GLASS`), so the board is laid out for the pocket and arranged for phones. Only a browser is believed: a paired screen (a device token) is what it paired as, so a small upright wall panel keeps the board's layer.
- **The server resolves.** The panel socket's hello (`backend/homeframe/api/panel_ws/hello.py`) hands a screen `dashboard.arrange` already resolved, without `shapes`, so the runtime draws one layer as it always did. The admin resolves the same way for its preview. Both sides are tested against the `resolve` and `shape_of` cases in `backend/tests/fixtures/arrange_cases.json`.
- **Stored as before.** `shapes` is left out of the record while empty, and a record without it resolves to the very same layer for every shape: boards saved before this load, store and draw unchanged.
- **One subscription.** The rules of every shape's layer are in the board's subscription.
- **In Arrange mode.** "Arrange for" picks all screens or a shape. A shape starts as a copy of the board's layer and is removed whole; "Restore to generated" resets the layer being arranged (the board's, or one shape's, which stays its own and empty); "Restore every screen" clears everything.

### Sizes

Still a flow, not a free grid. With any size set, the row is `is-sized`:

- across: a small tile is half a medium one, a large one twice (1, 2 and 4 columns of a row of implicit tracks);
- upright, off the dock and on a phone-sized glass: two to a row, a large tile the whole row, a small one shorter;
- on a phone-sized glass, a tile left alone at the end of the two-to-a-row flow takes the whole row. The tiles mark it (`is-odd-out`, `markOdd` in `frontend/src/pages/window-tiles.js`) counting only the tiles that show now, so a tile a rule hides leaves no hole and a large tile counts as a row of its own;
- in a theme's own grid: a large tile takes two of its cells.

A row with no sizes has no `is-sized` and keeps its equal tiles.

### Rules ("only show when…")

`when` holds any of: a time window (`after`, `before`, HH:MM in the screen's own time; `after` past `before` runs through midnight), presence (`home`: one of `people` is home; `room`: one of `sensors` says someone is in `room`, an occupancy `binary_sensor` on or a person's `sensor.homeframe_<person>_room` naming the room by name or `room_id`), and an entity's state (`entity`, `state`, any case; `invert` for "is not"). Every gate set must hold.

A gate that cannot say (its entity missing, `unavailable` or `unknown`) makes the rule **undecided** unless another gate already says no. The same function decides on the screens (`decide` in `frontend/src/core/arrange.js`) and on the server for the e-ink pictures (`decide` in `backend/homeframe/core/arrange.py`), and both are tested against one set of cases, `backend/tests/fixtures/arrange_cases.json`.

On a screen (`installTiles`):

- the rules are decided before the first paint, from the states the face mounts with, so a tile a rule hides is never drawn and then taken away;
- showing is at once; hiding waits `HIDE_HOLD_MS` (a minute) of "no", so a blinking sensor does not make the row jump; a closed time window hides at once, re-decided on the minute;
- undecided keeps what the tile showed (no flicker while Home Assistant restarts); with nothing shown yet, the tile shows;
- a tile is hidden with `hidden` on its node, which stays in place: nothing is re-inserted under a finger.

The rules' entities are in the board's subscription (`collect_entity_ids`), so a screen hears about them, and a dead one is flagged by **Validate** like any other.

### The preview

Arrange mode's preview is the real runtime in a device frame (`DevicePreview`) at the shape chosen: the board's own screen, an upright tablet (800 x 1280), a TV (1920 x 1080), a phone-sized glass (412 x 915), or a person's phone face at home or away (`?face=phone`, `?face=phone-away`: the window mounted with its phone context set to away, `awayBoard`, never written to the board). It loads the board's saved draft with `?draft=1&arrange=draft`, and the admin posts the unsaved arrangement to it as it changes (`frontend/src/runtime/preview-arrange.js`): the board is drawn again with it at once. The admin posts the layer the previewed shape draws (`resolveArrange`): "This screen" is the shape the board's screen size says. The pin is honored only on a draft load, which needs an admin's session, and only from the same-origin page that framed it; a wall never listens.

A rule added in the editor decides before the draft is saved (#149): the preview asks the server, over its draft socket, for the entities the posted rules read (`{"type": "preview_watch", "entity_ids": [...]}`), their states come back as a `state_changed`, and the board is drawn again so the rule is decided before the paint. Only a draft preview's socket is answered (an admin's session); on any other socket the message is ignored, so a wall's subscription is always exactly its published board's.

Rooms → a room → **Tiles & scenes** shows the room's board beside its picks with the same frame (#332). Once a pick differs from the published board, the admin asks the server for the board as Publish would make it (`POST /api/window/rooms/<room>/preview`, admins only: the same build as `PUT`, then thrown away, so nothing is saved, published or sent to a screen, and the board's draft is untouched), switches the frame to `?draft=1&arrange=draft`, and posts the answer with the arrangement: `window` is drawn in place of the draft's window, and `entity_ids` are asked over the draft socket as above, so a tile new to the board has its state. A pick Publish would refuse keeps the last good preview.

## Custom tiles (#42)

A board can also hold tiles other people wrote ([CUSTOM-TILES.md](CUSTOM-TILES.md)): `Dashboard.custom_tiles`, beside the pages like the arrangement, so regenerating the room's tiles keeps them. The runtime appends them to the room's tiles (`withCustomTiles`, `frontend/src/core/custom-tiles.js`) before the arrangement is applied, under the key `custom:<placement id>`, so Arrange mode orders, sizes, pins, hides and rules them like any tile. Each one runs in a sandboxed frame and is handed only the entities an admin bound to it. They are drawn by the runtime only: the e-ink pictures, the basic face and Homeframe for TV never have one.

## Custom links (#339)

A board can hold up to `MAX_CUSTOM_LINKS` (12) links (`Dashboard.links`, `backend/homeframe/models/dashboard.py` `CustomLink`): `{id, label, url, icon, kids, guests}`, beside the pages like the arrangement, so regenerating the tiles keeps them, and left out of the record while empty. The address is http or https only, with no name, password or secret query key in it (`check_link_url`; `linkUrlProblem` in `frontend/src/core/custom-links.js` says the same in the admin). They are not shared in a `.homeframe` file: an address is the household's own.

An `open` tile can carry an optional `url` of its own beside `path`: it is validated by `check_link_url`, stored in canonical form, and lives only in the board config. It is set in the existing tile editor (Rooms → a room → Tiles & scenes, or the board editor's Tiles tab): an `open` tile has an **Opens an outside page** choice, the name field and an address field, both checked with `linkUrlProblem` in the admin and `check_link_url` / `canonical_link_url` on the server. A board with no open tile can add one there with **Add a tile that opens a page**: the pick is `open:<n>` and it publishes as a new `open` tile with its name and address. The choice and the new-tile control are hidden while the feature is off. While the custom links feature is off, the url is not sent to screens and a tap opens the tile's `path` as before. With the feature on, a tap opens that page full screen in the same viewer and with the same frame check as a custom link, without adding a board link or a menu entry. Kid and Guest screens never show open tile urls, and their framing question is refused. Open tile urls do not open on Homeframe for TV, the e-ink pictures or the basic view.

Pages opened from a tile (its own `url`, or a board link its `path` names) are gated by the existing server-owned `allowed_embed_hosts` list (Setup → Network & sign-in, **Sites a board may embed**), checked in `GET /api/links/framing` on every tap: the page's host (hostname, plus a non-default port) must match an entry, case-insensitive, and an empty list refuses every outside page from a tile. A host not on the list never opens the viewer: the screen shows a short message on the board and stays where it was. An allowed page that refuses framing keeps the existing viewer message with its address; an allowed page that does not answer opens the viewer with a **did not load** message and Back. Board links opened from a tile are gated by this list too. The house menu does not list board links; it shows only Homeframe's own pages, such as Weather and Air quality (while the `air_quality` feature is on). When a room's tiles are published again, an open tile's `url`, `path`, `status_entity` and `icon` are kept.

- **Served** in the hello only while the opt-in `custom_links` feature is on (`api/panel_ws/hello.py`); a Kid or Guest screen gets only the links ticked for it (`permissions/service.py board_for`).
- **On a screen** a board link opens from an open tile whose `path` is `link:<id>` (`frontend/src/pages/window-menu.js`, `openPath`). The house menu shows only Homeframe's own pages and lists no board link. A press loads `pages/window-link.js`, which opens a detail screen (`detail/screen.js`: Back, the corner close, Escape, the system Back, the surface arbiter) with the page in a sandboxed frame (`LINK_SANDBOX`: scripts, same origin, forms, modals, storage access on a tap; no top navigation, popups or downloads; no referrer). First it asks `GET /api/links/framing` (`api/custom_links.py`, `core/framing.py`), which reads the page's own `X-Frame-Options` and `frame-ancestors` and answers whether this screen's origin may frame it; a refusal draws a message with the address instead of the browser's error. The page asks to stay awake (`data-hd-awake`), since taps inside it never reach the screen.
- **In the editor:** Design → Boards → a board → Settings → **Links** (`frontend/admin/components/BoardLinks.tsx`), with Home Assistant's sidebar pages offered from `GET /api/links/ha-panels`.
- **Not on** Homeframe for TV, the e-ink pictures or the basic view.

## Saving, publishing and history

A board has a draft and a published copy (`backend/homeframe/storage/dashboards.py`). The runtime reads only the published one; the admin's preview may read the draft (`?draft=1`, admins only). Publishing validates the draft, copies it to the published collection, keeps a version snapshot and tells every screen showing the board to reload. **History** lists the versions, and a rollback is a publish of an older one. The arrangement is part of the board, so all of this applies to it unchanged: undo and redo in the editor, save, publish, history and rollback.

**Duplicate board** (`POST /api/dashboards/{id}/duplicate`) copies the draft, arrangement and all, to `<id>-copy` as a new unpublished board.

## Where the code is

| What | Where |
| --- | --- |
| The board model, the arrangement's schema | `backend/homeframe/models/dashboard.py` |
| The arrangement's keys and rules (server, e-ink) | `backend/homeframe/core/arrange.py`, `backend/homeframe/eink/data.py` |
| Arrange mode's helpers | `backend/homeframe/api/arrange.py` |
| Generating a room's board | `backend/homeframe/api/window.py`, `backend/homeframe/core/window_plan.py`, `backend/homeframe/core/starter.py` |
| The arrangement on the screens | `frontend/src/core/arrange.js`, `frontend/src/pages/window-tiles.js`, `frontend/src/pages/window-phone.js` |
| Tiles for any device, pages | `frontend/src/core/device-tiles.js`, `backend/homeframe/core/device_tiles.py`, `frontend/src/pages/window-pages.js`, `frontend/src/pages/window-device-sheets.js` |
| Arrange mode | `frontend/admin/components/BoardArrange.tsx`, `BoardEditor.tsx` |
| The crawl's arranged board | `tools/uiqa/crawl/gate.py` (`arranged`, `arranged-rtl`), `frontend/src/harness/crawl-harness.js` (`?arrange=1`) |
