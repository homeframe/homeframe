# Tiles for any device

Put any device from Home Assistant on a board: a temperature, a switch, a lock, the washer, a plug's power, the robot vacuum, the alarm. Homeframe picks the tile that suits it, and you can change it.

## Do you need it?

Only if you want a tile for something the room does not offer by itself. A room already offers its lights, blinds, speaker or TV, heating, fans, timers, cameras and robot vacuum.

## What to set up, and where

Rooms → open a room → **Tiles & scenes** → **Add a device**. The list opens on the room's own devices. Choose another area, or **All areas**, for the rest of the house. Or browse: **By room** lists every device under its room, and **By kind** under what it is (lights, switches, sensors). Open a group to see what is in it. Typing a word still narrows the groups. You pick from the list. You never type an entity id.

The tile it gets:

| The device | The tile | What it shows |
| --- | --- | --- |
| A sensor with a number (temperature, humidity) | Sensor | The number and its unit |
| A sensor with words, or a select or number helper | Sensor | Its state in words |
| A binary sensor (door, motion, leak) | Sensor | Open or Closed, Motion or Clear, Wet or Dry. A tap opens its sheet |
| A switch or a toggle helper | Switch | On or Off. A tap switches it |
| A lock | Lock | Locked or Unlocked. A tap opens the door's sheet, and unlocking takes a second tap |
| A power sensor (W, kW) | Power now | The power it reads now, live |
| A washer, dryer or dishwasher | Appliance finished | Running while it runs, then **Done** when it finishes |
| A robot vacuum | Vacuum | Cleaning, Docked, Returning. A tap opens Start, Pause and Dock |
| An alarm panel | Alarm keypad | Disarmed or Armed. A tap opens the keypad |

When a device can be more than one kind of tile (a plug's power can be **Power now** or **Appliance finished**), a menu beside it on the list changes the kind. Then publish.

## Quiet until it matters

These tiles stay calm, and they ask for a look only when something is worth noticing:

- **Appliance finished** says **Done** with the time it finished. It stays that way for three hours, or until somebody taps it.
- **Lock**: a door left unlocked, open or jammed.
- **Alarm keypad**: the alarm going off, or about to.
- **Sensor**: a leak, smoke, gas, carbon monoxide or a fault.
- **Vacuum**: the vacuum reports an error.

Everything else is as quiet as a light that is off.

## The washer, dryer or dishwasher

Any one of these tells Homeframe that the machine is running:

- A binary sensor that is on while it runs, such as a vibration or "running" sensor. **Done** shows once it turns off.
- A sensor that says words, such as Home Connect's or SmartThings' "Running" and "Finished".
- A smart plug that measures power. Pick the plug's power sensor and choose **Appliance finished**. The machine counts as running above 5 W, and as done once the power has stayed low for three minutes, so a pause to soak is not the end. Each screen remembers the cycle in its own storage, so a reload or a restart in the middle of a cycle still says Done when it ends, and a Done somebody tapped stays quiet after a reload. A screen that was off for the whole end of the cycle cannot know it finished.

### How long it has left

While it runs, the clock on the board says how long the machine has left, such as **Dryer 14 min**, and so does the board when it rests. It needs the machine to say so: a sensor on the same device with its finish time or its time left (SmartThings, Home Connect, LG ThinQ and Miele have one), found when you add the tile, or the time left among the machine's own attributes. A plug's power or a vibration sensor cannot know, so their machines show no countdown. If you added the tile before this, publish the room again under **Tiles & scenes** to have its finish time found.

## The alarm keypad

The keypad sends the code to Home Assistant, which checks it. Homeframe keeps no copy, and the digits show on the screen as dots. The buttons are the ones your panel has: Arm home, Arm away, Arm night, Disarm. If the panel needs no code, disarming takes a second tap.

## Who can use them

Locks and the alarm follow the screen's profile ([Kid, guest and simple screens](../PERMISSIONS.md)). A Kid or Guest screen never shows a lock or alarm tile, and Homeframe refuses the command even if one is sent. A switch or a vacuum follows what the profile allows. Please do not test the alarm keypad on a real alarm. Use Home Assistant's demo alarm, `manual` alarm panel or a test panel.

## More than six tiles

A board's row holds six tiles. Add more, up to 24, and the rest go on a second page (and a third, and a fourth). Swipe across the tiles, or use the arrow keys or Page Down on a keyboard or remote, to reach them. Small dots under the row show which page you are on. A screen starts on the first page and goes back to it when it rests, or after a minute with nobody touching it, so keep the tiles that matter most there. **Arrange tiles** can put a tile on a page of your choice. See [Arranging a board](arranging-boards.md).

## Common problems

- **The device is not in the list**: the list leaves out buttons, events and anything else that has no state worth a tile. If it is a sensor, check that Home Assistant has not disabled or hidden it.
- **The washer never says Done**: check which sensor you picked. A plug's energy sensor (kWh) only counts up. Pick its power sensor (W) instead.
- **"That device is not in Home Assistant any more"**: it was renamed or removed. Pick it again from the list.
