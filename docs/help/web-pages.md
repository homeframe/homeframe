# Web pages on a board

Show a web page or a dashboard you already have on the board itself: a Home Assistant dashboard, a Grafana dashboard, a weather radar, the school's lunch menu. It can be a **tile** among the room's tiles, or a **page of the board** of its own, next to Home, that fills the screen.

A web page on a board is a [custom link](custom-links.md) that you choose to show on the board too. It stays in the ⋮ menu as well. Custom links are off until you turn them on in **Features**.

## Put a page on a board

1. Open **Boards**, pick the board, and choose **Settings**.
2. Under **Links**, add a link (or choose the pencil on one you have) with its **Name** and **Address**.
3. Set **Where it shows** to **In the menu and as a tile** or **In the menu and as a page of the board**.
4. Pick how often to **Load it again**. Leave it at **Never** for a page that keeps itself up to date, like a Home Assistant or Grafana dashboard. A radar loop or a lunch menu that doesn't update on its own can load again every few minutes, hours or once a day.
5. Choose **Add link** (or **Done**), then **Save** and **Publish** the board.

When you add the link, Homeframe asks the site whether other pages may show it. If the site says no, the editor tells you right there and offers to **Keep it in the menu** instead (see below).

A board shows up to 3 links as a tile or a page. Each one is a whole site running on the screen, and a small computer like a Raspberry Pi has room for only a few.

### As a tile

The tile goes after the room's other tiles, with the link's name and picture on it. You can move it, make it small or large and give it an "Only show when" rule under **Arrange tiles**, like any tile ([Arranging a board](arranging-boards.md)). A large tile gives the page the most room.

### As a page of the board

The page gets its own tab (or a place on the rail) after the board's [named pages](arranging-boards.md#named-pages). A board without named pages gets tabs: **Home**, with the board's tiles, and the page. Like any page past Home, it goes back to Home when the screen rests, or after a few minutes with nobody touching the screen. The screen can't see taps inside the page, so it counts those as nobody touching it.

## On the screens

- Until the page has loaded, the tile or the page says it is opening. The page then fades in. Nothing flashes.
- A page runs only while you can see it. On another page of tiles, on another page of the board, while the screen rests or sleeps, Homeframe lets the page go, which saves power on a wall screen. It loads again when it is back on the glass.
- **Load it again** loads the page behind the one shown and swaps them once it's in, so the page never goes blank.
- If a page doesn't load within half a minute, the screen says **The page isn't answering** and tries again at the next refresh, or when the screen wakes.

Homeframe for TV and the e-ink pictures don't show web pages.

## "This site doesn't allow being shown inside another page"

Many sites say they may only be shown as a page of their own, never inside another site's page (in their `X-Frame-Options` or `Content-Security-Policy: frame-ancestors` headers). A browser then refuses to show them in a tile or a page. Homeframe reads what the site says, both when you add the link and on each screen, and never works around it: it doesn't fetch the page for the screen or pass it on.

When a site refuses, keep it as a link in the menu. Opening it there, the screen says it can't show the page and gives its address, to open on a phone or a computer. Some sites have a setting that lets other pages show them: Grafana's is `allow_embedding = true` in its `[security]` settings.

## Home Assistant dashboards

A Home Assistant dashboard works well as a page of the board. It needs three things.

**1. Let Home Assistant be shown inside another page.** Home Assistant refuses by default, unless the screen opened Homeframe from Home Assistant's own address (the add-on's page). Add this to `configuration.yaml` and restart Home Assistant:

```yaml
http:
  use_x_frame_options: false
```

On a home network that only your screens reach, that is usually fine. If your Home Assistant is reachable from the internet, think it over first. [Custom links](custom-links.md#this-page-cant-be-shown-here) says more.

**2. Use a kiosk address.** A dashboard shown on a board doesn't need Home Assistant's sidebar and header. Use the dashboard's own address, for example `http://homeassistant.local:8123/dashboard-wall/0`, and hide the sidebar and header with the [kiosk-mode](https://github.com/NemesisRE/kiosk-mode) card from HACS, which takes `?kiosk` at the end of the address: `http://homeassistant.local:8123/dashboard-wall/0?kiosk`. Pick the dashboard from **From Home Assistant** to fill in its address.

**3. Sign the screen in.** The dashboard signs in as it does in a browser tab, inside the frame. There are two good ways for a wall screen:

- **A trusted network.** Home Assistant's [trusted networks](https://www.home-assistant.io/docs/authentication/providers/#trusted-networks) sign-in lets screens on your home network in without a password, as a user you pick. Give the wall screens their own Home Assistant user that isn't an administrator, and set `allow_bypass_login: true` so it signs in by itself.
- **Sign in once, inside the frame.** Open the page on the screen, sign in once with a Home Assistant user made for the screens, and tick **Keep me logged in**. The screen's browser keeps that sign-in for the page. Some browsers keep a site shown inside another site apart from the same site opened in a tab, so sign in inside the frame, not in another tab.

Homeframe never stores a Home Assistant password and never puts one in an address: an address with a password or a token in it (`access_token=...`) is refused. A long-lived access token belongs to Homeframe's own connection to Home Assistant (**Settings → Connections**), never in a link. If a dashboard asks for one, use a trusted network or sign in once instead.

## What a page may do

The page runs in a frame that lets it do what a dashboard needs: run its own scripts, keep its own sign-in and send its forms. It may not move the screen to another page, open new windows, start downloads, go full screen, play sound by itself, or use the screen's camera, microphone or location. No address and no sign-in of Homeframe's is ever passed to it, not even where it was opened from. Only an admin sets a page's address, in the board editor; nobody can change it from a screen.
