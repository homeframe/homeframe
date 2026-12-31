# Heating schedule

A weekly schedule for each thermostat: warm when the house is up, cooler at night and while everyone is out. The family changes it on a wall screen or a phone, and Homeframe's own server sets the thermostat at each change. It is off until you turn it on.

## Do you need it?

Only if your thermostat has no schedule you like, or the one it has is hard to change. If the house already runs one, leave this off (see [Already have a schedule?](#already-have-a-schedule) below).

## Turn it on

1. Under **Rooms → Heating schedule**, pick a thermostat under **Add a thermostat**. It starts with a plain schedule: 68° at 6:30 AM and 5 PM on weekdays, 62° at 8:30 AM and 10 PM, and 68° from 8 AM to 10:30 PM on the weekend (20° and 17° in a house that uses Celsius).
2. Press **Save**. This also turns the feature on under **Features**.

Turning the feature off under **Features** stops every schedule at once, and the thermostats keep whatever they were last set to.

## Change it on a screen or phone

Open the thermostat from its tile, on a wall screen or on a phone. **Schedule** is under the temperature and the mode:

- **Weekdays** and **Weekend**, or each day of the week once **Each day** is picked.
- Each change is a time and a temperature, with big − and + buttons: the time moves 30 minutes a press, the temperature one degree (half a degree in Celsius). Up to six changes a day.
- **Add a change**, **Remove**, then **Save**. Nothing changes until you press Save.
- **Schedule on** and **Schedule off** turn this thermostat's schedule on and off without losing it.

If the screen has no schedule for the thermostat yet, **Make a schedule** starts one with the plain schedule above.

A change for "right now" (a new temperature for the change in force) is set on the thermostat as soon as you save.

## Changes made by hand

A change made on the thermostat itself, on its tile, in Home Assistant or by voice holds until the next scheduled change. Homeframe sets each change once and never again, so it never fights you. The screen says **Held until 10:00 PM** while it does.

A thermostat that is off, or cooling, is left alone: a heating schedule never turns the heat on and never sets an air conditioner to a heating number. Turn the heat on and the schedule picks it up at the next change.

## Who may change it

Set under **Rooms → Heating schedule**:

- **Who may change it on screens**: anyone who may already set that thermostat, or only with a grown-up's PIN. With the PIN, a wall screen asks for the PIN of an adult (the same PIN that approves chores) when someone presses Save. An adult on their own phone is not asked.
- **Hide it on Kid screens** (on by default): a screen or a phone with the Kid profile does not show the schedule at all. Even when it is shown, a Kid profile can change it only if you allowed it heating and cooling under **People → Permissions**, the same as the thermostat's own buttons ([Who may do what](../PERMISSIONS.md)).

Wrong PINs count toward the screen's limit, as everywhere else. Each saved change is written to Activity, with whose PIN it was.

## While everyone is out

**When everyone is out** is one of:

- **Keep the schedule**: nothing changes (the default).
- **Skip the schedule**: the thermostat is left alone until someone is back, and then the change in force is set.
- **Set the away temperature**: the away temperature is set once, and the change in force when someone is back.

"Everyone is out" means every person Homeframe keeps (under **People**) is away from home in Home Assistant. One person whose location is unknown is not "out". You can also pick an **Away switch**, such as an `input_boolean` you turn on for a trip: while it is on, the house counts as away.

## Temperatures and units

The schedule uses the house's temperature unit: Fahrenheit in US English unless you picked otherwise under **Settings → Language and units**. If Home Assistant uses the other unit, Homeframe converts at the thermostat. Temperatures stay inside the thermostat's own range, and a heat/cool thermostat (Ecobee's Auto, for example) is given the schedule's temperature as its heat-to, with its cool-to moved up if it would be too close.

## Already have a schedule?

Homeframe does not read or change other schedules, so two schedules would take turns overriding each other. Keep one:

- **A Home Assistant schedule helper** (`schedule.*`) with an automation that sets the thermostat, or the Scheduler card from HACS: either turn that automation off, or leave this feature off and keep using it.
- **The thermostat's own schedule** (Ecobee comfort settings, Nest's schedule, Honeywell's program, a smart TRV's own times): turn it off in the thermostat's app (on a Nest, turn off Auto-Schedule; on an Ecobee, set the schedule to hold or remove its comfort setting times), or leave this feature off.

The schedule only runs while it is turned on here, so nothing happens to a thermostat Homeframe has no schedule for.

## Common problems

- **Nothing happened at the time**: check that the feature is on under **Features**, the schedule says **Schedule on**, and the thermostat was heating (not off or cooling). If Home Assistant was not reachable, Homeframe tries again every minute.
- **The temperature is a little off**: the thermostat rounds to its own step (half a degree, a whole degree), and some thermostats keep a gap between heat-to and cool-to.
- **The schedule is not on a screen**: the feature is off, the screen has the Kid profile with **Hide it on Kid screens** on, or the thermostat is not on that screen's boards.
