# E-ink displays

A battery e-ink display shows a calm picture of the day (weather, the week's events, who is home, open doors, the note) and wakes a few times an hour, so it runs for weeks.

## Which displays

- **TRMNL firmware** displays: TRMNL OG (800×480), TRMNL X, and other boards running TRMNL's open firmware. No coding: type Homeframe's address in the display's Wi-Fi setup.
- **ESPHome** boards: the Seeed reTerminal E1001, and a Waveshare 7.5-inch panel on its ESP32 driver board. Homeframe writes the configuration; you flash it from the [ESPHome](esphome.md) add-on.

- **Kindle and Kobo e-readers** that can run a TRMNL client (TRMNL's own for Kindle, Kobo or KOReader). A Kindle needs a jailbreak. Not yet run on a real reader: Screens → E-ink → **Add a Kindle or Kobo** shows the key and address to put in the client's files.

## What to set up, and where

Screens → Add a screen → **E-ink**, and follow the steps for your display. A TRMNL display shows a code; type it in Homeframe. [TRMNL's bring-your-own-server guide](https://docs.usetrmnl.com/go/diy/byos).

## How often it refreshes

Slower at night and when nobody is home, faster when someone is in the room, and half as often on a low battery. An alert can wake it early.

## Pages

The house list (the board's tiles, the doors and locks) shows as many lines as fit. A longer list is shown a page at a time, and **2/3** next to the heading says which page you're on. The first page is the home page: it starts with anything that wants a look, like an open door.

- **With a button** (TRMNL, reTerminal E1001): press it for the next page. After the last page it goes back to the first. At its next wake that isn't a press, it goes back to the first page. A reTerminal needs its configuration from this version: copy it again from Screens → E-ink → **Config** and flash it.
- **On its own**: the page turns at the display's first wake after the time set in its **Settings** → **Turn the page** (every 30 minutes unless you change it). The display only changes when it wakes, so the page waits for a wake. Turning pages never wakes it early.

A small display (2.9-inch) shows one line, so it has no pages.

### Named pages

If the display's board has named pages (like **Home**, **Kids** and **Outside**), the display shows them one at a time, each under its own name, and turns between them the same two ways: a press of its button, or on its own at the time you set in **Turn the page**. Set it to **Never on its own** to keep the first page up and only change it with the button.

The first page also shows anything on the other pages that wants a look, so an open garage door on **Outside** is never hidden. A page with nothing an e-ink display can show (only cameras, say) is skipped.

### Sports

If the board has a **Sports** tile, your teams are lines in the list: the score while a game is on (in a black box, so it reads across the room), the final for about a day after, and the next game's day and time. A team with no game this week is left out. Pick your teams under **Household → Sports**.

## Common problems

- **"Home Assistant is not reachable"** on the picture: Homeframe drew it while Home Assistant was down; it fixes itself on the next refresh.
