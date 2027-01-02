# Getting started

Homeframe puts your home on screens: wall screens, tablets, TVs, phones and e-ink displays. It shows and controls what Home Assistant already knows, and nothing else is required. No Home Assistant? It still does calendars, weather, photos, lists and chores: see [Without Home Assistant](../STANDALONE.md).

## What you need

- **Home Assistant**, running, with your devices in it and sorted into areas. See [Connecting Home Assistant](home-assistant.md).
- **A machine for Homeframe.** Either the Home Assistant add-on (if you run Home Assistant OS), or Docker on any always-on computer on your home network.
- **One screen.** Any tablet, phone, spare monitor with a Raspberry Pi, or Android TV. See the [Hardware guide](hardware-guide.md).

That is the whole minimal install. Everything else (cameras, music, photos, presence, voice) is a feature you turn on later, and each one tells you what it needs. See [Choosing your features](choosing-your-features.md).

## The steps

1. **Install Homeframe.** In Home Assistant: Settings → Apps → Install app → ⋮ → Repositories, add the Homeframe repository (older versions: Settings → Add-ons → Add-on store), install **Homeframe** and open its web UI. With Docker, on the machine that stays on:

   ```bash
   mkdir homeframe && cd homeframe
   curl -fsSL -o compose.yml https://raw.githubusercontent.com/homeframe/homeframe/main/deploy/compose.release.yml
   docker compose up -d
   ```

   then open `http://<server>:8080/admin` (`<server>` is that machine's name or IP address). More in [Install the server](../INSTALL.md).
2. **Create your account.** The first account is the admin. Its password needs 12 or more characters. Homeframe starts in your browser's language when it has words for it; change it under Settings → Language and units.
3. **Connect Home Assistant.** The add-on is connected already. Otherwise type its address and press **Sign in with Home Assistant** (see [Connecting Home Assistant](home-assistant.md)). No Home Assistant? Answer **I don't use it**.
4. **Pick your first room.** The room your first screen is in. Have everything ready? **Connect my systems now** does the connections first.
5. **Add the screen.** Open `/pair` in its browser: it shows a code and appears in the guide, with **Set it up**. The screen is named for its room ("Kitchen screen").
6. **Its board.** The room's starter board, made from what Home Assistant has in that area: keep it, or **Start blank**.
7. **Try it.** **Ring a test doorbell** and look at the screen. Without Home Assistant, **Dinner's ready** puts a message on it.

After Done, the rest is there when you want it (without Home Assistant, your calendars and your town's weather come first): other rooms, people, what you have (cameras, Plex, Music Assistant, calendars, photos, recipes) and pictures. A screen in no room gets the house board.

![Adding a screen in the admin: the new screen shows a code, and typing it under Add a screen pairs it](../images/add-screen-pairing.png)

## Starter boards

A starter board is an ordinary board, made from the room's Home Assistant area:

- the room's lights and their scenes, blinds, the thermostat, its speaker or TV, and its camera;
- on every board: the weather, today's events, who is home, and the doors and locks, shown but never unlocked from the screen (unlock from Home Assistant, or add a lock button yourself);
- a kitchen leads with timers, with recipes when Mealie is connected; a bedroom is a bedside clock with the next alarm that dims to deep red at night; a living room shows what is playing, with the TV remote and Watch.

Change any of it under Rooms → Tiles & scenes. A board you have made or changed is never replaced: starter boards are only made for rooms that have none.

## What is on from the start

Boards for each room, alerts (doors left unlocked, the garage open, leaks, smoke, a screen gone offline), photos on resting screens (sample photos until you connect your own), notes, night mode, the PIN for locks and backups. These need only Home Assistant.

## Common problems

- **No rooms appear.** Your devices are not in areas yet. Add areas in Home Assistant (Settings → Areas, labels & zones), then press Refresh in Homeframe.
- **Rooms are there but boards are empty.** The room's devices are in Home Assistant but not assigned to that area.
- **"Home Assistant: not connected".** See [Connecting Home Assistant](home-assistant.md#common-problems).
