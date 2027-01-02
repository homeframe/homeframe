# Custom links

Put your own pages on a board's tiles: an app in Home Assistant with its own page (a darts scorer, a maintenance list, an add-on's page), one of your Home Assistant dashboards, or any site. A tap opens the page full screen, under the tile's name, with **Back** and a close button (✕) in the corner. It works on wall screens, tablets and phones that show the board.

The screen's menu (**⋮**) shows only Homeframe's own pages, such as **Weather** and **Air quality**. A tile's outside page and a board link do not add menu items.

Custom links is off until you turn it on. It is a beta feature.

## What you need

- Admin access to Homeframe, to turn the feature on and change the board.
- A board to put the tile on. An **open** tile on the board is a tile that opens a page; the tile editor shows **Opens an outside page** only for an open tile. A board with no open tile gets one with **Add a tile that opens a page**, shown in the tile editor while **Custom links** is on.
- The page's address, starting with `http://` or `https://`.
- For a Home Assistant page, the address of your own Home Assistant.
- The page's site on the list under **Settings → Network & sign-in → Sites a board may embed** (see below).

A link can also show on the board itself, as a tile or as a page of the board: see [Web pages on a board](web-pages.md).

## Turn it on

Open **Features** in the admin. If **Custom links** is not in the list, switch on **Show beta features**, or search for it in **Find a feature**. Turn **Custom links** on. The screens reload on their own, and the tile editor shows **Opens an outside page** on open tiles and **Add a tile that opens a page**.

## Allow the page's site

1. Open **Settings → Network & sign-in**.
2. Find **Sites a board may embed**.
3. Type the sites' hosts, separated by commas. Type the name or IP address only, not `http://` or a path. Add the port when it is not the usual one for `http://` or `https://`. For example: `recipes.example.com,example.com:8443`.
4. For a Home Assistant page, add the host of your own Home Assistant: the name or IP address you open Home Assistant at, and the port when it is not the usual one. For example, if you open Home Assistant at `http://homeassistant.local:8123`, add `homeassistant.local:8123`; if you open it at `https://ha.example.com`, add `ha.example.com`.
5. Choose **Save**.

The list also covers the web page tile. An empty list refuses every outside page from a tile. A page whose host is not on the list does not open: the tile stays on the screen and says **This page can't be opened here**. Every page opened from a tile is checked against this list: the address you set on the tile, and a board link a tile opens. A change to the list applies to the next tile tap, without reloading the screen.

A Home Assistant page can also refuse to be shown inside Homeframe; see [When a page does not open](#when-a-page-does-not-open).

## Put a page on a tile

1. Open the tile editor: **Rooms → the room → Tiles & scenes**, or **Design → Boards → the board → Tiles & scenes**, or **Screens → the screen → Edit what this shows**.
2. Find the open tile: its row has an **Opens an outside page** box below its name. Keep the tile's name, or type a new one in the box at the top of its row. If the board has no open tile, choose **Add a tile that opens a page** instead. A new row appears, labelled **Outside page** and marked **Open tile**, with **Opens an outside page** already ticked. Type the tile's name in the box at the top of the row.
3. On an existing open tile, tick **Opens an outside page**. An **Address for** box appears below the tile's name, for example **Address for Weather**. On a new tile the box is already there.
4. Type the page's address, starting with `http://` or `https://`. For example `http://homeassistant.local:8123/my-app` or `https://example.com/page`.
5. Publish the board: choose **Publish** in the board editor, or **Publish changes** (or **Create and publish** for a room with no board yet) in the room's tiles.

The screen's menu does not change. A tap opens the page. An existing open tile keeps its name, icon and live value. A tile added with **Add a tile that opens a page** has no live value: it shows its name and **Open**.

Only `http://` and `https://` addresses are taken. An address with no site in it, with spaces, with a name and password in it, or with a password or token in it (such as `access_token=...`) is refused: a Home Assistant page signs in on its own, the way it does in a browser. Homeframe does not publish the board. It says what is wrong beside the address box.

To change the page, change the address and publish the board.

## Turn it off or remove a page

To remove the page from one tile, open its tile editor, untick **Opens an outside page**, and publish the board. The address is removed. A tile that has its own action goes back to that action. A tile added with **Add a tile that opens a page** has no other action: it stays on the board and does nothing when tapped.

To remove a tile, choose **Remove** on its row in the tile editor and publish the board. This removes any tile, including one added with **Add a tile that opens a page**.

To turn the feature off, open **Features** and turn **Custom links** off. The screens reload on their own. The **Opens an outside page** choice, the address box and **Add a tile that opens a page** are not shown, and a tap does not open the tile's outside page. Tiles stay on the board and the stored addresses are kept for when you turn **Custom links** on again.

## Home Assistant add-on pages

For a Home Assistant add-on page, use its sidebar address: your own Home Assistant's address, then the add-on's part after it. **From Home Assistant** in a board's **Links** list gives that address. Do not use an address with `hassio_ingress` in it: that address changes and stops working.

## On the screens

An open tile that has a live value keeps it, such as a weather icon and temperature or a pollen level, instead of the word **Open**. The live value stays after you publish the board and after you return from the page. If the live value has no data right now, the tile shows its normal text (its set value, or **Open** if it has none) and shows the live value again when the data comes back.

- **Back**, the ✕ in the corner, **Escape** on a keyboard and a tablet's own back button all close the page and return to the board as you left it: the same place and the same values. When you are already back, the same back action changes nothing. Escape works while the page itself does not have the keyboard: tap the title bar first if it does.
- A keyboard or a remote reaches the page with **Tab**, between Back and ✕.
- An alert, a doorbell's camera or a timer still comes up in front of the page.
- The screen cannot see your taps inside the page. It keeps the page open while you use it, and lets the screen rest about 45 minutes after you last touched the screen outside the page (the title bar, Back), as it does with a recipe you are cooking from.

Homeframe for TV, the e-ink pictures and the basic view do not open pages from tiles.

## Kid and Guest screens

A page from another site can show and change anything it likes, and Homeframe cannot see into it. A Kid or Guest screen (**People → Permissions**) never opens a tile's own outside page. A board link is left off the board for a Kid or Guest screen unless you tick **Show on Kid screens too** or **Show on Guest screens too** for that link under **Design → Boards** → the board → **Settings** → **Links**.

## A board's own links

**Design → Boards** → the board → **Settings** → **Links** holds a board's own link list (up to 12), separate from tile pages. The menu does not list these links. Some boards made earlier have a tile that opens one of these links; it still opens, and the page must be on the **Sites a board may embed** list too.

You can still add or change links there. **From Home Assistant** fills in the name and address of a page in Home Assistant's sidebar. Choose a **Picture** if you like, tick **Show on Kid screens too** or **Show on Guest screens too** for Kid and Guest screens, and use the pencil, arrows and bin to change, reorder or remove a link. Choose **Save** and **Publish** the board after a change. A link's address follows the same rules as a tile's address.

## When a page does not open

- **This page can't be opened here**: the page's site is not on the **Sites a board may embed** list. The tile stays on the screen and nothing opens.
- **This page did not load**: the site did not answer. The page area opens with **This page did not load** and the reason **The site did not answer. Check the address, or try again later.**, with **Back**.
- **This page can't be shown here**: the site refuses to be shown inside another page. The page area says **This page can't be shown here** and shows the address to open on a phone or a computer instead. The screen asks Homeframe first. Homeframe never fetches the page for the screen or passes it on: it only reads what the site says about being shown.

### Home Assistant pages

**Home Assistant refuses by default.** Its pages are shown only on a page from the same address: the same `http` or `https`, the same name or IP address, and the same port. A screen that opens Homeframe at Homeframe's own address is another site, so a Home Assistant page is refused there. You have two ways round this:

- **Let Home Assistant be shown by other sites.** Add this to Home Assistant's `configuration.yaml` and restart Home Assistant:

  ```yaml
  http:
    use_x_frame_options: false
  ```

  Any site can then show your Home Assistant inside its own page. On a home network that only your screens reach, that is usually fine; if your Home Assistant is reachable from the internet, think it over first.

- **Open the screen from Home Assistant's own address.** A screen that shows Homeframe from inside Home Assistant (the Homeframe add-on's page, at Home Assistant's address) is on the same site as Home Assistant, and its pages are shown. This works on any Home Assistant install: use that install's own address. Opening Homeframe from Homeframe's own address, or from another Home Assistant install, counts as another site.

Other sites (a news site, a bank) usually refuse too, and nothing on your side changes that. Open them on a phone.

## Signing in

A Home Assistant page signs in as it does in a browser tab. If it asks you to sign in inside the frame, sign in once there; the screen's browser remembers it. Some browsers keep the sign-in of a site shown inside another site apart from the same site opened on its own, so signing in once in a normal tab may not be enough: signing in inside the frame is what counts.

A screen that uses the Home Assistant add-on page may ask you to sign in to Home Assistant again when its session expires or the add-on restarts.

## What a page may do

Each page runs in a frame that lets it do what an app needs: run its own scripts, keep its own sign-in, send its forms and ask "Are you sure?". It may not move the screen to another page, open new windows, start downloads, or use the screen's camera or microphone. No address of Homeframe's and no sign-in of Homeframe's is ever passed to it.
