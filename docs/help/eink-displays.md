# E-ink displays

A battery e-ink display shows a calm picture of the day (weather, the week's events, who is home, open doors, the note) and wakes a few times an hour, so it runs for weeks.

## Which displays

- **TRMNL firmware** displays: TRMNL OG (800×480), TRMNL X, and other boards running TRMNL's open firmware. No coding: type Homeframe's address in the display's Wi-Fi setup.
- **ESPHome** boards: the Seeed reTerminal E1001, and a Waveshare 7.5-inch panel on its ESP32 driver board. Homeframe writes the configuration; you flash it from the [ESPHome](esphome.md) add-on.

- **Kindle and Kobo e-readers** that can run a TRMNL client (TRMNL's own for Kindle, Kobo or KOReader). A Kindle needs a jailbreak. Not yet run on a real reader: Screens → E-ink → **Add a Kindle or Kobo** shows the key and address to put in the client's files.

## What to set up, and where

Screens → Add a screen → **E-ink**, and follow the steps for your display. Once added, a display is in the Screens list with the walls and TVs, with its status; its name opens its page. A TRMNL display shows a code; type it in Homeframe. [TRMNL's bring-your-own-server guide](https://docs.usetrmnl.com/go/diy/byos).

## Pick a layout

A display starts with the usual picture: the day, what's next, who is home and the house list. To give it another, open its **Settings** and pick a **Layout**. The picture there is the display's own, at its size and in its grays, before you save.

- **The week's calendar**: today and the next six days, each with its events.
- **Big type**: the day, the weather and what's next, large enough to read across a room.
- **Family board**: today's [chores](chores.md) by person and the week's dinners, from [Mealie](mealie.md) or [Homeframe's own meal plan](home-meal-plan.md). If the house uses only one of them, it gets the whole picture. With neither, the display shows Big type.
- **Photo and the day**: one photo a day, with the day beside or under it. The photos are the ones this room's screens show, with the same people left out. If no photo can be read, the display shows Big type until one can.

Every layout shows alerts and open doors in a band across the top, when the picture was drawn, and the battery when it is low. They change at the same wakes as the usual picture, so the battery lasts as long. A 2.9-inch display shows a short form of each: seven days with a dot per event, or tonight's dinner and who still has chores.

**When a guest has the room.** If a screen in the display's room has the Guest profile ([who can do what](who-can-do-what.md)), the display shows only the day, the weather, alerts and your notes, in big type: no calendar, people, chores, meals, photos or doors. That goes for every layout, the usual one too, and ends when the Guest profile does. The [Guest staying](guest-staying.md) switch is something else: it keeps lights off and doesn't change the picture.

## How often it refreshes

Slower at night and when nobody is home, faster when someone is in the room, and half as often on a low battery. An alert can wake it early.

## Pages

The house list (the board's tiles, the doors and locks) shows as many lines as fit. A longer list is shown a page at a time, and **2/3** next to the heading says which page you're on. The first page is the home page: it starts with anything that wants a look, like an open door.

- **With a button** (TRMNL, reTerminal E1001): press it for the next page. After the last page it goes back to the first. At its next wake that isn't a press, it goes back to the first page. A reTerminal needs its configuration from this version: copy it again from Screens → E-ink → **Config** and flash it.
- **On its own**: the page turns at the display's first wake after the time set in its **Settings** → **Turn the page** (every 30 minutes unless you change it). The display only changes when it wakes, so the page waits for a wake. Turning pages never wakes it early. Each turn is a full refresh of the panel (the black-and-white flash), so the page never turns on its own more often than every 15 minutes, or every 30 minutes on a display set to grays, which take longer to draw.

The other layouts have no house list, so they are always one page. A small display (2.9-inch) shows one line, so it has no pages.

### Named pages

If the display's board has named pages (like **Home**, **Kids** and **Outside**), the display shows them one at a time, each under its own name, and turns between them the same two ways: a press of its button, or on its own at the time you set in **Turn the page**. Set it to **Never on its own** to keep the first page up and only change it with the button.

The first page also shows anything on the other pages that wants a look, so an open garage door on **Outside** is never hidden. A page with nothing an e-ink display can show (only cameras, say) is skipped.

To keep a display on one page, open its **Settings** and pick the page under **Show**: a display in the kids' room can show only **Kids**. It then shows that page under its name, with anything on the other pages that wants a look, like an open door. Its button and **Turn the page** only turn a long page's own pages. **Every page, in turn** goes back to showing them all. If the page is removed from the board, or the display is moved to a board without it, the display shows every page in turn again. **Show** is only there when the display's board has named pages.

### Sports

If the board has a **Sports** tile, your teams are lines in the list: the score while a game is on (in a black box, so it reads across the room), the final for about a day after, and the next game's day and time. A team with no game this week is left out. Pick your teams under **Household → Sports**.

## Common problems

- **"Home Assistant is not reachable"** on the picture: Homeframe drew it while Home Assistant was down; it fixes itself on the next refresh.
