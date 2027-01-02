# Custom links

Put your own pages on a board's tiles: an app in Home Assistant with its own page (a darts scorer, a maintenance list, an add-on's page), one of your Home Assistant dashboards, or any site. A tap opens the page full screen, with **Back** and a close button (✕) in the corner. Each board has its own links. The house menu shows only Homeframe's own pages, such as Weather and Air quality.

Custom links are off until you turn them on.

A link can also show on the board itself, as a tile or as a page of the board: see [Web pages on a board](web-pages.md).

## Turn it on

Open **Features**, find **Custom links** and turn it on.

## Add a link

1. Open **Boards**, pick the board, and choose **Settings**.
2. Find **Links** and choose **Add a link**.
3. Type a **Name** and the page's **Address**. The address starts with `http://` or `https://`, for example `http://homeassistant.local:8123/my-app`.
4. Pick a **Picture** if you like.
5. Choose **Add link**, then **Save** and **Publish** the board.

**From Home Assistant** lists the pages in Home Assistant's sidebar (add-ons, integrations' own pages and your dashboards). Picking one fills in the name and the address; check them before you add the link. You can always type any address instead.

Use the arrows to change the order, the pencil to change a link, and the bin to remove it. A board holds up to 12 links.

Only `http://` and `https://` addresses are taken. An address with a name and password in it, or a password or token in it (`access_token=...`), is refused: a Home Assistant page signs in on its own, the way it does in any browser.

## A tile that opens a page

An **open** tile can open a page of its own without adding a link to the board. Open **Rooms**, pick the room and find **Tiles & scenes** (the same list is the board editor's **Tiles** tab). Pick the tile, tick **Opens an outside page**, keep or type its **Name**, type the page's **Address**, then publish. The address follows the same rules as a link. A board link is used by an open tile whose path names it (`link:<id>`).

Tiles may only open hosts listed in **Settings → Network & sign-in → Sites a board may embed**, the comma-separated list that also covers the web page tile. For example `recipes.example.com,example.com:8443`. The list must contain the host of your own Home Assistant: the address you open Home Assistant at, which is its name or IP address, and the port when it has one, for example `homeassistant.local:8123`. A Home Assistant page opened from a tile is refused unless that host is on the list. An empty list refuses every outside page from a tile. A page that is not on the list does not open: the tile stays on the screen and says the page can't be opened here. An allowed page that refuses to be shown gives the message below; one that does not answer opens the page area with a **did not load** message and **Back**. A change to the list applies to the next tile tap, without reloading the screen. Every page opened from a tile is gated by this list, whether it is the tile's own address or a board link its path names.

## Kid and Guest screens

A page from another site can show and change anything it likes, and Homeframe cannot see into it. So a Kid or Guest screen (**People → Permissions**) leaves a link off the board unless you tick **Show on Kid screens too** or **Show on Guest screens too** for that link.

## On the screens

A board link opens from an open tile whose path names it (`link:<id>`) on any wall screen, tablet and phone that shows the board. The house menu lists no links: it shows only Homeframe's own pages.

- **Back**, the ✕ in the corner, **Escape** on a keyboard and a tablet's own back button all close the page. Escape works while the page itself does not have the keyboard: tap the title bar first if it does.
- A keyboard or a remote reaches the page with **Tab**, between Back and ✕.
- An alert, a doorbell's camera or a timer still comes up in front of the page.
- The screen cannot see your taps inside the page. It keeps the page open while you use it, and lets the screen rest about 45 minutes after you last touched the screen outside the page (the title bar, Back), as it does with a recipe you are cooking from.

Homeframe for TV and the e-ink pictures don't show links.

## "This page can't be shown here"

A site can say it may only be shown on its own pages, never inside another site's page. A browser then refuses to show it, so the screen asks Homeframe first, and if the site refuses, the screen says so and shows the address to open on a phone or a computer instead. Homeframe never fetches the page for the screen or passes it on: it only reads what the site says about being shown.

**Home Assistant refuses by default.** Its pages are shown only on a page from the same address: the same `http` or `https`, the same name or IP address, and the same port. A wall screen opened at Homeframe's own address is another site, so a Home Assistant page is refused there. You have two ways round this:

- **Let Home Assistant be shown by other sites.** Add this to Home Assistant's `configuration.yaml` and restart Home Assistant:

  ```yaml
  http:
    use_x_frame_options: false
  ```

  Any site can then show your Home Assistant inside its own page. On a home network that only your screens reach, that is usually fine; if your Home Assistant is reachable from the internet, think it over first.

- **Open the screen from Home Assistant's own address.** A screen that shows Homeframe from inside Home Assistant (the Homeframe add-on's page, at Home Assistant's address) is on the same site as Home Assistant, and its pages are shown. This works on any Home Assistant install, and the address is that install's own address. A screen that opens Homeframe from a different Home Assistant install, or from Homeframe's own address, counts as another site.

Other sites (a news site, a bank) usually refuse too and nothing on your side changes that. Open them on a phone.

## Signing in

A Home Assistant page signs in as it does in a browser tab. If it asks you to sign in inside the frame, sign in once there; the screen's browser remembers it. Some browsers keep the sign-in of a site shown inside another site apart from the same site opened on its own, so signing in once in a normal tab may not be enough: signing in inside the frame is what counts.

A screen that signs in to Home Assistant through the add-on page may ask for that sign-in again when its session expires or the add-on restarts.

For an add-on, use the address of its page in Home Assistant's sidebar (`http://homeassistant.local:8123/` and the add-on's part after it), which **From Home Assistant** gives you. An address with `hassio_ingress` in it changes and stops working.

## What a page may do

Each page runs in a frame that lets it do what an app needs: run its own scripts, keep its own sign-in, send its forms and ask "Are you sure?". It may not move the screen to another page, open new windows, start downloads, or use the screen's camera or microphone. No address of Homeframe's and no sign-in of Homeframe's is ever passed to it.
