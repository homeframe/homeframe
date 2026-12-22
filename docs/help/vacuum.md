# Robot vacuum

Start, pause and send the vacuum home from a screen.

## Do you need it?

Only if you have a robot vacuum in Home Assistant, such as Roomba, Roborock or Ecovacs.

## What to set up, and where

Add it with its integration in Home Assistant ([vacuum entities](https://www.home-assistant.io/integrations/vacuum/)). Then add it to a board: Rooms → open the room it is in → **Tiles & scenes**, and press **+** with its name. A vacuum in another room, or in no room, is under **Add a device**. See [Tiles for any device](tiles-for-any-device.md).

The tile shows what it is doing (Cleaning, Docked, Returning) and asks for a look only when the vacuum reports an error. A tap opens **Start**, **Pause** and **Dock**, with its battery.

## How Homeframe finds it

Any `vacuum` entity. A room offers the vacuums in its area. It never adds one by itself.

## Common problems

- **Buttons do nothing**: some vacuums support only some actions. Check the vacuum's controls in Home Assistant first.
- **A kid's or a guest's screen cannot start it**: the screen's profile decides who may use vacuums ([Kid, guest and simple screens](../PERMISSIONS.md)).
