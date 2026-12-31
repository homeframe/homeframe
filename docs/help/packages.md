# Packages

The screens can say how many packages come today, which ones were delivered, and when a package is left at the door. Everything comes from what Home Assistant already knows. Homeframe never asks for your carrier, store or email sign-in.

Packages is off until you turn it on under **Features**. Then open **Household → Packages**.

## Where the packages come from

Homeframe finds these in Home Assistant on its own:

- **Mail and Packages** (from [HACS](https://github.com/moralmunky/Home-Assistant-Mail-And-Packages)). It reads your email inside Home Assistant and counts each carrier's packages for today: USPS, UPS, FedEx, DHL, Amazon and others. This gives "2 packages today" and the names of what was delivered.
- **17TRACK** ([the 17TRACK integration](https://www.home-assistant.io/integrations/seventeentrack/)). It counts the packages on your 17TRACK account by status. It doesn't know which day a package comes, so the screens say what's "on the way", and say "delivered" when a package's status changes to delivered.
- **A camera that spots packages.** Frigate's integration makes a `binary_sensor.<camera>_package_occupancy` for each camera that tracks packages, and one for each of the camera's zones (`<zone>_package_occupancy`), which goes with that camera. UniFi Protect, Reolink and other cameras have their own package sensors. When one turns on, the screens say a package is at the door, and the door's camera is a tap away.

You can also pick any sensor by hand under **Pick a sensor**: a sensor whose number is the packages coming today, or the packages delivered today, or a binary sensor that's on while a package is at the door. A sensor you don't want read can be set aside with **Don't use**.

With none of these, Packages shows nothing, and the page says what to add.

## What the screens show

- **The wall's glance:** "2 packages today", "Delivered: UPS and Amazon", or "A package is at the door". On a small screen with room for one line, a package at the door goes first, after a severe weather alert.
- **The Packages tile:** "At the door" (lit up), "2 coming", "1 delivered", or "None today". When a package is at the door, the tile shows its picture: Frigate's own still of the package when the camera is Frigate's, else the camera's latest picture from Home Assistant. Tap it to see the door's camera. Add it to a board under **Rooms**, from the room's list of tiles. It's offered once Packages is on.
- **The TV:** on a TV whose **At home** card shows packages, the same line, in the TV's language, and on its morning screen. A TV set up with a packages counter from Home Assistant shows this line in its place whenever there's something to say.
- **The morning brief:** a **Packages today** part you can turn on under **Household → Morning brief**. It's said in the house's language (English, German or Arabic so far).
- **Small ESP32 touchscreens:** the line under the weather says it, the same line a followed team's game and the air use. A game on now comes first, then a package at the door, then the air, then today's deliveries. It's hidden while none of them has anything to say. A screen set up before needs its config installed again to get that line. In a Japanese or Chinese house the line is in that language.
- **E-ink displays:** the same line under the date, after trash day. On a small display with room for one line, it's shown when there's no event to show.

## Alerts

Each alert is off until you turn it on under **Household → Packages → Alerts**:

- **When a package is delivered:** a short alert on the walls and TVs, with the carrier's name.
- **When a camera sees a package at the door:** an alert with the camera, which stays until the package is gone. It comes once a visit: a second camera or a zone that sees the same package doesn't send another.
- **Remind us to bring it in:** while a package is still at the door, a reminder at dusk (when Home Assistant's sun sets, or 6 PM without it), when it starts to rain (from your weather in Home Assistant), and after a while (2 hours unless you pick another). Each reminder comes once a visit.

**Send these to our phones too** (off until you turn it on) also sends the alerts you turned on to each adult whose phone is set up under **People**: through Homeframe's app, the Home Assistant app or ntfy, whichever they use. The one for a package at the door leaves their phone once the package is brought in.

## Guest screens

A screen with the **Guest** profile, which can't see the cameras, is still told a package is at the door, but never which camera sees it: its tile shows no picture and doesn't open the camera, and its alert has no live view. The same goes for any screen or person kept from the cameras under **Permissions**.

## Common problems

- **Nothing shows:** check that Packages is on under **Features**, and that **Household → Packages** lists a sensor. Mail and Packages and 17TRACK sensors are found by their names, so a renamed sensor may need to be picked by hand.
- **The count looks wrong:** Mail and Packages reads your email, and some carriers' emails don't say a package was delivered. Compare with the sensor in Home Assistant: Homeframe shows what it says.
- **"Delivered" from 17TRACK after a restart:** today's deliveries are kept across a restart and cleared at midnight. A package delivered while Homeframe was off shows as delivered when it comes back, without an alert.
