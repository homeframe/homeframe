# Clock faces

A wall screen or a tablet can rest on a clock instead of photos. There are six
faces to pick from:

| Face | What it shows |
| --- | --- |
| **Time and date** | The time with the day and date under it. The clock screens always had. |
| **Big time** | The time alone, as big as the screen allows, and the date small under it. |
| **Analog** | An hour and a minute hand on a dial, and the date. |
| **In words (English)** | "It's quarter past ten, in the evening", to the nearest five minutes. A screen in another language shows **Big time** instead. |
| **Flip clock** | Each digit on a card of its own. A card turns down when its digit changes. |
| **Night: dim and warm** | The time in dim warm ink on black and nothing else, for a bedroom. |

Every face follows the house's 12- or 24-hour setting and the house's time
zone, and turns once a minute. They are drawn to be read across a room, even
on a small 800x480 screen, and they are light enough for a Raspberry Pi: no
face redraws itself between minutes. Where a screen asks for less motion,
the flip clock's cards change without turning.

Each face wears the screen's **Resting palette** (dark, the theme's or light).
At night, when the board goes to its night look, every face goes to the same
dim warm ink on black. The night face is always dark.

## Pick a face for every screen on a screensaver

In the admin, go to **Design → Screensavers**, open a screensaver and set
**On the walls and tablets** to **A clock face**. Then choose the
**Clock face** and save. Every wall, tablet and TV using that screensaver
rests on it.

## Pick a face for one TV

Under **Screens → the TV → Screensaver**, set **On this TV** to a face, or to
**Photos** to keep photos whatever its screensaver shows. **As its
screensaver** goes back to the screensaver's choice. The same choice is on
the TV itself, under Settings → Screensaver face. The TV draws the face
itself, once a minute, and moves it a little every minute so nothing is
burned into the screen.

## Pick a face for one screen

On the screen's page, under **When it rests and at night**, choose a
**Clock face** and save. That screen rests on the clock you picked, whatever
its screensaver shows. **As its screensaver** goes back to the screensaver's
choice.

## What does not change

- The screen still rests after the screensaver's **Start after** time, and
  a touch wakes it as before.
- A screen set to the **Night screen** at night shows its night buttons, as
  before.
- On a TV, any key still wakes it, and a face shows no weather line.
