# A guest staying over

Someone is sleeping in the spare room or the office. Turn on that room's **Guest staying** switch, and nothing Homeframe does by itself turns its lights on while they are there. The morning lights, a wake-up light, a rule, a scene on a schedule and "all lights on" all leave the room dark. Somebody asking still works: a tap on a light, asking by voice, or the room's own light switch.

The switch turns itself off **the next morning at 11** (checkout time), so the room doesn't stay held by mistake. You can move that time or set no end.

## Set it up

1. In the admin, open **Features** and turn on **Guest staying over**.
2. Open **Automations → Ready-made** and find **A guest staying over**.
3. Tick the rooms that offer it, for example the office and the spare room.
4. Choose **Save rooms**.

Rooms are your Home Assistant areas. A room's lights are the lights Home Assistant has in that area.

## Turn it on and off

- **On the room's own screen:** open the menu and choose **Guest staying**. Only that room's screens have it.
- **On a phone:** open the room in the house menu or in app mode (**Rooms →** the room). **Guest staying** has a switch, and the line under it says when it ends.
- **By voice:** "guest mode on in the office", "a guest is staying in the office for two nights", "guest mode off in the office". With no room said, it is the room you are in.
- **In Home Assistant:** each room that offers it has a switch, **Guest staying in** *room*, on the Homeframe server's device.

While it is on, the room's screen shows **Guest staying · on** in its menu, and the switch's line says the end time ("Until tomorrow, 11:00 AM"). **An hour earlier** and **An hour later** move it, **No end time** keeps it on until someone turns it off, and **Until tomorrow morning** puts the 11 AM end back.

A screen in a room can switch only its own room. A phone, or someone's own Homeframe app, can switch any room that offers it. A stay is kept on the server, so a restart keeps it, and it ends on time even if the server was off at 11.

## What it holds back

While a guest is staying in a room, Homeframe leaves its lights off when it would turn them on by itself:

- **The morning:** the lights that follow you on the way to the kitchen skip the room.
- **A guest arriving:** the evening lights for a Guest screen's room stay off.
- **Alarms:** a wake-up light in the room doesn't come up, and an alarm's lights leave it out.
- **The OK-to-wake clock's light** in the room.
- **Rules:** a rule that turns on a light, a light group or a scene that has the room's lights in it. A scene is one thing, so a scene with one of the room's lights waits until the stay ends. A light group is opened up and its other lights still come on.
- **Game mode** dimming and putting the lights back when a console stops.
- **A TV's alert flash** on another input, and **a chore's unlock** that turns on a light.
- **"All lights on":** a tap that turns on lights in more than one room (a tile or a light group for the whole house, several areas at once) turns on every room but this one.

What still works:

- **Asking for the room's lights:** its light tiles, its room sheet, asking by voice, the wall switch. Homeframe only holds back what it does by itself.
- **"All lights off"** and everything else that turns lights off.
- **Your own scripts** that Homeframe runs (an alarm's wake routine, the cook timer's script). Homeframe can't see what a script turns on: check the switch in the script itself (below).
- **Home Assistant's own automations** and its own voice assistant. Use the switch as a condition (below).

## Use it in your own Home Assistant automations

Add the [Homeframe integration](homeframe-integration.md) to Home Assistant. Each room that offers Guest staying gets a switch, for example `switch.homeframe_guest_staying_in_office`. Its `until` attribute is when it turns itself off.

To keep a motion light from coming on while a guest sleeps there, add a condition:

```yaml
automation:
  - alias: "Office motion light"
    triggers:
      - trigger: state
        entity_id: binary_sensor.office_motion
        to: "on"
    conditions:
      - condition: state
        entity_id: switch.homeframe_guest_staying_in_office
        state: "off"
    actions:
      - action: light.turn_on
        target:
          area_id: office
```

The entity id comes from the room's name. Find yours under **Settings → Devices & services → Homeframe**, on the Homeframe server's device.

## If a light still comes on

- Check that the light is in the room's area in Home Assistant. A light in no area, or in another area, isn't held back.
- Something outside Homeframe may have turned it on: a Home Assistant automation, a motion light built into the bulb or switch, or a voice assistant. Add the condition above to the automation.
- Tell us on GitHub which light came on and what turned it on. Guest staying over is in beta.
