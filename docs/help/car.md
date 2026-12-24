# Your car

The car's battery, range, charging and lock on screens and the TV's info panel.

## Do you need it?

Only if your car has a Home Assistant integration.

## What to install, and where

Add your car's integration to Home Assistant, for example [Tesla Fleet](https://www.home-assistant.io/integrations/tesla_fleet/), Teslemetry, Kia/Hyundai, BMW, Volvo or Ford. Homeframe finds the car by itself. If you have more than one, pick which one under Screens → the TV → What the info lines read → Which car.

## How Homeframe finds it

Homeframe recognizes the common car integrations. For any other integration, a device with a battery level and a range is taken to be a car (a phone is never taken for one). It picks the car's battery, range, charging and cable from the car's own entities, keeps its climate and locks out of your rooms, and fills in the TV's car when the house has one car. You can change any of them by hand.

## Remote start

When the car's integration has a remote start (a button or a switch, such as **Remote start** or **Start engine**), the car's lines on a wall's People sheet have a **Start** button. It is guarded like a door's lock: it takes a second tap, then an adult's PIN, and the server asks for the PIN whatever the screen does. Each adult sets their PIN under their account. With no PIN set, it does not start. A kid's or a guest's screen never shows it, and the server refuses it there. Homeframe does not start a car on its own, from a rule or from a TV.

## Common problems

- **There is no Start button**: the car's integration has no remote start Homeframe can find (a button or a switch with "remote start" or "start engine" in its name), or the screen is a kid's or a guest's.
- **The car's lock appears in a room**: the car integration is not one Homeframe recognizes. Move the car out of the room's area in Home Assistant.
