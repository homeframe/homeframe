---
keywords: [moving from a Home Assistant dashboard, Lovelace, wall tablet dashboard, kiosk app, replace dashboard, switch from Fully Kiosk, import dashboard]
---

# Moving from a Home Assistant dashboard

You have a tablet on the wall with a Home Assistant dashboard in a kiosk app. This is how to put Homeframe on it, one screen at a time, and how to keep the parts you like. There is no import: Homeframe doesn't read a dashboard's cards or YAML. It makes each room's board from your areas instead.

*What this page says about Fully Kiosk Browser is from [its documentation](https://www.fully-kiosk.com/docs/en/features/remote-admin), and about Home Assistant from [its own](https://www.home-assistant.io/dashboards/), read on January 2, 2027.*

## Is it a good swap for you?

If you have one tablet and like the dashboard on it, keep it. If you want to design the page yourself, Home Assistant's dashboards do that and Homeframe doesn't. Homeframe is worth it from the second screen on, or when you want the calendar, chores and lists next to the lights. [How Homeframe is different](../COMPARE.md) has the longer answer.

Nothing in Home Assistant has to change. Your dashboards, automations and the Home Assistant app keep working beside Homeframe.

## What becomes what

| Today | In Homeframe |
| --- | --- |
| A view for a room | The room's board, made from its Home Assistant area ([Rooms and areas](rooms-and-areas.md)) |
| Cards for lights, blinds, climate, media | The room's tiles; any other entity as a [tile for any device](tiles-for-any-device.md) |
| Conditional cards | **Only show when** on a tile ([Arranging a board](arranging-boards.md)) |
| Calendar and to-do cards | [Calendars](calendars.md) and [lists](todo-lists.md), read from the same entities |
| Camera cards | [Cameras from Home Assistant](cameras-from-home-assistant.md), or [Frigate](frigate.md) |
| A doorbell popup you automated | [The doorbell](doorbell.md), on from the start. Turn your own off, or both appear |
| Automations that dim or wake the tablet | The screen's own night and wake settings. Turn yours off for that tablet |
| Custom cards | No match. See below for keeping the page |

## Before you start

1. **Put every device in its area** in Home Assistant. Boards come from areas, so this is most of the work.
2. **Save your kiosk app's settings.** Fully Kiosk Browser can export them to a file from its Remote Admin, which needs its Plus license.
3. **Note the address the tablet opens now**, so you can go back.

## Move one tablet

1. [Install Homeframe](install-paths.md) as a Home Assistant add-on or with Docker, and [connect Home Assistant](home-assistant.md).
2. Open the room under **Boards**, choose **Arrange tiles**, and put them in the order you want.
3. Put it on the tablet, one of two ways:
   - **Keep the kiosk app.** Under **Screens → Add a screen → Another screen app**, add the tablet as it is: [Fully Kiosk](fully-kiosk.md), [FreeKiosk](freekiosk.md), [WallPanel](wallpanel.md), [TouchKio](touchkio.md) or [Kiosk Satellite](kiosk-satellite.md). Homeframe opens the board in it and runs the screen. What it can do differs by app ([the table](../ADOPT-KIOSKS.md)). [Panel Assistant](panel-assistant.md) shows only Home Assistant dashboards, so Homeframe can run its screen but not put a board on it.
   - **Use the Homeframe app**, which does more and is free: [Android tablets](android-tablet.md).
4. Turn off the automations that drive this tablet, so two things don't fight over its screen.

Live with one screen for a week, then do the next.

## Keep a dashboard you like

A board can show a Home Assistant dashboard as a tile or as a page of its own, next to Home. It needs three settings, and [Web pages on a board](web-pages.md#home-assistant-dashboards) goes through them. That is the way to keep a floor plan or a custom card.

## What Homeframe doesn't do

- Read Lovelace YAML, or run custom cards.
- Place cards freely. Tiles go in rows.
- Report a phone's location or sensors to Home Assistant. Keep the Home Assistant app for that.

## Going back

Open the kiosk app's settings, or import the file you saved, and give it the old address again. Then delete the screen under **Screens**. Homeframe changes nothing in your dashboards.
