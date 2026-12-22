# Energy use

Today's electricity use and cost on a screen.

## Do you need it?

Only if you want an energy tile. It needs a meter Home Assistant can read.

## What to set up, and where

Set up Home Assistant's energy dashboard: Settings → Dashboards → Energy, and add your grid consumption (and solar, gas or a price, if you have them). [Home Assistant energy docs](https://www.home-assistant.io/docs/energy/).

Then add the tile: Rooms → open a room → **Tiles & scenes**, and press **+ Energy**. It is offered once Home Assistant has a grid source. The tile shows today's use and its cost. A tap shows today and this week.

For the power the house (or one plug) uses right now, add its power sensor with **Add a device**. It becomes a **Power now** tile. See [Tiles for any device](tiles-for-any-device.md).

## How Homeframe finds it

Homeframe reads the energy settings and statistics from Home Assistant.

## Common problems

- **"Energy data unavailable"**: the energy dashboard has no grid source yet.
- **"No price data"**, or no cost on the tile: add a price or a cost sensor in the energy settings.
- **No + Energy on the room's list**: Home Assistant's energy dashboard has no grid source yet.
