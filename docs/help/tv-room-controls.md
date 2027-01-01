# Room controls over any TV app

While someone watches Plex, YouTube or any other app on a Homeframe TV, one remote key opens a small panel in the top corner with that room's controls: its lights, its scene buttons, its speaker's volume and its thermostat. The show keeps playing underneath. Back, or the same key again, closes the panel.

It's off until you turn it on, one TV at a time.

## Turn it on

1. In the admin, open the TV's page and its **Buttons** tab.
2. Under **Room controls over other apps**, turn on **Open room controls with a remote key**.
3. Pick the **Key**: Bookmark, one of the colored keys, F1 or F2, or **Another key…** and type Android's name for it (such as `KEYCODE_F3`). Pick a key the apps you watch don't need: while room controls are on, that key opens the panel in every app.
4. **Save**. The TV gets it at once.

The section then says whether the TV is ready. It needs two things on the TV:

- **Display over other apps** allowed for Homeframe. A TV that Homeframe set up over its debugging connection has it already. Otherwise, on the TV, open Settings → Apps → Special app access → Display over other apps and turn on Homeframe (the TV app's own Settings → Alerts over other apps opens that list).
- **Homeframe's remote-key service**, the same one that runs the sleep-timer key and music mode's volume keys. Homeframe turns it on when it installs the app. If the section says it's off, turn on Homeframe under the TV's Settings → Accessibility, or install the app again from the **Device** tab.

Without either one, the key does nothing at all: it goes to the app in front as if Homeframe weren't there. The Amazon Appstore build can't show anything over other apps, so room controls can't open on it.

Holding a key down can't open the panel. To tell a long press from a short one, Homeframe would have to hold back every press of that key from the app in front, so it uses a key of its own instead.

## What's in the panel

One column, top to bottom:

- **Lights**: Turn all on or off, then each of the room's lights with its state. These are the lights picked under **Lights button** (or the room's lights from Home Assistant). OK switches one.
- **Scenes**: the TV's one-press buttons that run a scene, by their labels. OK runs one.
- **Volume**: the speaker picked under **This room's speaker**. ◀ and ▶ change it in steps of 5%.
- **Thermostat**: the thermostat picked for the TV. ◀ and ▶ change its set point by its own step; a heat-and-cool thermostat moves both ends.

A level is sent once you stop pressing, so holding the key is one change, not twenty. A part the TV doesn't have is left out. On a Kid or Guest TV, only what its profile may switch is listed, and a guest's TV has no speaker volume.

On a screen in Arabic or another right-to-left language the panel sits in the top-left corner and reads right to left: ◀ raises a level and ▶ lowers it, the way the row runs.

## What it never does

- While the panel is closed, there's no window at all, so it can't take a key or the focus from the app in front.
- It doesn't pause, seek or change what's playing, and it doesn't touch the TV's own volume.
- It asks the server for nothing new: it shows the states the TV already watches. Switching goes the way the home screen's own buttons go, with the same checks as the wall screens.
- After 20 seconds without a key, it closes by itself, as the sleep menu does.
