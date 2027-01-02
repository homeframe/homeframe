<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/lockup-dark.svg">
    <img src="docs/brand/lockup-light.svg" alt="Homeframe" height="56">
  </picture>
</h1>

[![Latest release](https://img.shields.io/github/v/release/homeframe/homeframe?label=release)](https://github.com/homeframe/homeframe/releases/latest)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Works with Home Assistant](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fhomeframe%2Fhomeframe%2Fha-compat-badge%2Fha-compat.json)](https://github.com/homeframe/homeframe/actions/workflows/ha-nightly.yml)
[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support%20the%20project-ff5e5b?logo=ko-fi&logoColor=white)](https://ko-fi.com/homeframe)

## One home for all the screens in your house.

Put your home on a tablet, a TV, a wall or a phone. Each screen shows what its room needs: the calendar, the lights, who's at the door.

**[Ring the doorbell in the live demo](https://homeframe.github.io/homeframe/demo/?device=wall&room=kitchen&time=day&event=doorbell).** Nothing to install.

- **Someone's at the door.** Every awake screen shows it. One tap says "I'll get it".
- **Kids and guests can touch it.** Give their screen a Kid or Guest profile and it can't open a lock, the garage or a door.
- **The family's day is on the wall.** Calendar, chores, shopping list and photos.

**Already run Home Assistant?** Homeframe finds it, you sign in, and your areas become rooms. No token to copy.
**No Home Assistant?** You still get the calendar, weather, chores, lists and photos. You need a computer at home that stays on, such as a Raspberry Pi, a mini PC or a NAS.

## Install

**As a Home Assistant add-on** (Home Assistant OS):

[![Add the Homeframe add-on repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhomeframe%2Fhomeframe)

1. Press the button, or in Home Assistant go to **Settings → Apps → Install app → ⋮ → Repositories** and add `https://github.com/homeframe/homeframe`.
2. Open **Homeframe**, press **Install**, then **Start**.
3. Press **Open Web UI**. Setup opens, already connected to Home Assistant.

<details>
<summary><b>With Docker, on any computer that stays on</b></summary>

```bash
mkdir homeframe && cd homeframe
curl -fsSL -o compose.yml https://raw.githubusercontent.com/homeframe/homeframe/main/deploy/compose.release.yml
docker compose up -d
```

Right away, open **http://&lt;your-server&gt;:8080/admin** from your home network and make the first account: until it exists, whoever reaches the port first can make it. Don't open the port to the internet before then. You'll see **Welcome** and a form for the first account; its password needs 12 or more characters. From outside your home network the form also asks for the setup code that `docker logs homeframe` shows. Setup then asks about Home Assistant: press **Sign in with Home Assistant**, or answer that you don't use it. To build from source or pin a version, see [docs/INSTALL.md](docs/INSTALL.md).

</details>

Setup ends with your first screen showing its room. It takes a few minutes.

> **Found this in HACS or Home Assistant's Marketplace?** That's the
> integration. It connects Home Assistant to a Homeframe server and does
> nothing without one, so install the add-on (or Docker) above first.

<p align="center">
  <a href="https://homeframe.github.io/homeframe/demo/"><img src="docs/media/try-the-live-demo.svg" alt="Try the live demo" height="56"></a>
</p>

![Five screens of one made-up house: the living room TV in music mode, the kitchen wall with the morning's weather and calendar, the bedside clock, a phone, and the hall's e-ink board](docs/media/hero.png)

<a href="https://homeframe.github.io/homeframe/media/homeframe-film.mp4"><img src="docs/media/homeframe-film-play.png" alt="Play the 53-second film with narration: a day in a house with Homeframe, from the morning to the doorbell to bedtime" width="100%"></a>

<p align="center"><sub>A day in the house, in under a minute, with sound. The rooms are made for the film; every screen in it is the real app.<br>
In the live demo, go straight to a moment:
<a href="https://homeframe.github.io/homeframe/demo/?device=tablet&amp;room=kitchen&amp;time=day&amp;event=music">music in every room</a> ·
<a href="https://homeframe.github.io/homeframe/demo/?device=bedside&amp;room=bedroom&amp;time=night">the bedside at night</a> ·
<a href="https://homeframe.github.io/homeframe/demo/?device=tv&amp;time=evening">the TV</a> ·
<a href="https://homeframe.github.io/homeframe/demo/?device=wall&amp;time=day&amp;ha=0">without Home Assistant</a> ·
<a href="https://homeframe.github.io/homeframe/demo/?device=setup&amp;setup=pair">add a screen</a></sub></p>

## What happens on its own

Homeframe knows every screen, which room it is in, who lives in the house and where they are. So some things need **no automation to write**:

| | |
| --- | --- |
| <img src="docs/media/moment-doorbell.webp" alt="The doorbell rings: the front door's camera on the kitchen's screen"> | **The doorbell rings.** The door's camera comes up on every screen that is awake, picture-in-picture on the TVs, and on the phones of whoever is out. A sleeping room stays quiet. |
| <img src="docs/media/moment-dinner.webp" alt="Dinner's ready: one tap, and the screen says who heard"> | **Dinner's ready.** One tap on any screen reaches each person at home where they are, and clears everywhere once they have seen it. |
| <img src="docs/media/day-night.webp" alt="Day, evening and night on a wall screen"> | **Night.** Each screen follows the sun, its room and its own night: calm by day, really dark at night, awake when you walk up. |

More of these, and the settings that shape them: [docs/MOMENTS.md](docs/MOMENTS.md).

## After setup

- **More screens:** Screens → Add a screen. A browser on any tablet, phone or computer shows a code and the admin lists it; a Raspberry Pi, the Android tablet app, an Android TV and e-ink displays each have a guide in the admin and in [the docs](docs/ADD-A-SCREEN.md).
- **Without Home Assistant:** calendars from Google, iCloud or Outlook with a color per person, the weather for your town, photos (uploads, iCloud shared albums, Immich), lists, chores, notes and countdowns. You give up lights, locks, sensors and presence; connect Home Assistant later and everything you set up stays. See [Without Home Assistant](docs/STANDALONE.md) and [a self-hosted alternative to a family calendar display](docs/guides/skylight-hearth-alternative.md).
- **Home Assistant automations (optional):** the **Homeframe integration** lets automations put alerts, cameras, notes and announcements on screens, and shows every screen as a device. In Home Assistant, **Settings → Marketplace** (or HACS), search for **Homeframe**, download it and restart; then **Settings → Devices & services** offers it. With Docker, paste a token from Homeframe's admin ([docs/HOME-ASSISTANT.md](docs/HOME-ASSISTANT.md)).
- **Run the demo house yourself:** `docker run --rm -p 8080:8080 ghcr.io/homeframe/homeframe-demo`, then open <http://localhost:8080> (`demo` / `homeframe-demo`). It is the real server with a made-up family and a mock Home Assistant; nothing leaves your machine ([docs/DEMO.md](docs/DEMO.md)).

## Why Homeframe

Home Assistant's dashboards are good. Putting them on the screens around a house is still a job of its own: a kiosk app on each tablet, a browser in kiosk mode on a Pi, something else for the TV, each set up and looked after separately. Homeframe is that missing part.

- **One system for every screen.** Walls, tablets, phones, TVs and e-ink share the same rooms, people, themes and alerts. Add a screen by the code it shows; never edit a file on it.
- **Your TV joins the house.** Android TV and Google TV get a home screen with the room's lights, cameras that pop up when someone is at the door, and whole-home music on the remote. The server installs and updates the app.
- **Screens that behave like appliances.** Dark at night and awake when you walk up. They keep the time and ring their alarms when the server or the Wi-Fi is away, update when nobody is looking, and go back by themselves if an update goes wrong ([docs/OFFLINE.md](docs/OFFLINE.md)).
- **Safe to hand to anyone.** Kid, Guest and Simple screens do only what you allow, checked on the server. A guest's access ends on its last day. Locks, the garage and the alarm can ask for a PIN ([docs/PERMISSIONS.md](docs/PERMISSIONS.md)).
- **Start with what you have.** A tablet already running Fully Kiosk Browser, WallPanel, FreeKiosk, TouchKio, Kiosk Satellite or Panel Assistant is adopted as it is ([docs/ADOPT-KIOSKS.md](docs/ADOPT-KIOSKS.md)).

Everything beyond one screen is **optional**: each feature says what it needs, and the admin tells you what is missing ([docs/FEATURES.md](docs/FEATURES.md)).

## See it

| | |
| --- | --- |
| ![Jamie's chores checked off on the kitchen wall: the points and the goal count up](docs/media/chores.webp) | ![The family calendar on the kitchen wall: the coming days as a list, then the month](docs/media/calendar.webp) |
| **Chores** — checked off on the wall the kids walk past, with points toward a goal | **The family calendar** — your own calendars, with dinner and trash day beside them |
| ![The TV app: music mode, the weather and the playlists](docs/media/tv.webp) | ![The living room's wall screen: the lights' sheet opens and a light goes off](docs/media/wall.webp) |
| **On the TV** — music mode, the weather and the playlists, from across the room | **On the wall** — the room's lights, blinds, heating and music, a tap away |
| ![Music mode on a kitchen tablet: every room, one queue](docs/media/music.webp) | ![Beside the bed: a deep red clock that stays dark](docs/media/bedside.webp) |
| **Music mode** — one queue in any set of rooms | **Beside the bed** — the next alarm, the lights, and deep red at night |
| ![Closing the blinds from a phone](docs/media/phone.webp) | ![The hall's board on an e-ink panel](docs/media/eink.webp) |
| **On a phone** — the same house in your pocket | **E-ink** — the day at a glance, drawn by the server for the panel |
| ![The same wall in five of the eleven themes](docs/media/themes.webp) | ![Adding a screen: it shows a code, you type it in the admin](docs/media/setup.webp) |
| **Eleven themes** — for the house, a room or one screen | **Adding a screen is a code** — the screen shows it, you type it |

There is also [a silent one-minute tour](https://homeframe.github.io/homeframe/media/homeframe-tour.mp4) of the demo, and [a narrated walk through the screens alone](https://homeframe.github.io/homeframe/media/homeframe-promo.mp4) (70 seconds). Every picture shows the demo house, filmed by a script (`tools/media/record.py`).

## What it does

| Area | Highlights |
| --- | --- |
| **Rooms and boards** | Each screen shows its room's lights, blinds, climate, music and cameras; templates to start from; arrange, size, pin or hide tiles; themes for the whole house, a room or one screen |
| **Family** | Shared calendar (add events on the wall), chores and rewards, kids' profiles, meal plan and recipes (with Mealie), notes, photos sent from a phone, countdowns |
| **Cameras and alerts** | Frigate or Home Assistant cameras on any screen; doorbell and visitor popups in the occupied rooms; locks, garage, leaks and smoke alerts |
| **Music and TV** | Music Assistant on every screen, whole-home music mode; a full TV home screen with house controls, camera popups and Plex rows |
| **Night and screen care** | Truly dark screens at night, wake on approach or touch, alarms and sleep sounds, burn-in and battery care |
| **People and permissions** | Room presence, Kid, Guest and Simple profiles, a guest board with the Wi-Fi as a code to join, a PIN for locks, garage and alarm |
| **Running it** | Pairing by code, network discovery, signed over-the-air updates that go back by themselves, backups, an activity log, every screen's health on one page |

The full list, with what each feature needs: [docs/FEATURES.md](docs/FEATURES.md).
Install recipes by goal ("cameras on my TV", "a proper wall screen"):
[docs/INSTALL-PATHS.md](docs/INSTALL-PATHS.md).

## Supported devices

| Screen | How | Status |
| --- | --- | --- |
| Raspberry Pi 5 / 4 / 3 with an HDMI, USB or DSI touchscreen | Homeframe screen agent (installed from the admin) | Pi 5 and Pi 3 tested daily; Pi 4 should work |
| x86 mini PC | The Homeframe mini PC image (a USB stick that sets the PC up), or the screen agent on Debian 13 | Beta: installs in virtual PCs (UEFI, Secure Boot, BIOS) and on its first mini PC |
| Android tablets, Android 9+ | Homeframe tablet app (installed from the admin on Android 11+, by hand on 9 and 10), or the kiosk app already on it | Samsung Galaxy Tab tested daily |
| iPad, phones, any computer | A browser | Phones tested daily. An iPad works: boards, photos, cameras and alerts. Homeframe cannot turn an iPad's screen off from the browser, so its night is a black picture |
| Android TV / Google TV, Android 9+ | Homeframe TV app (installed from the admin) | Google TV Streamer and NVIDIA SHIELD tested daily |
| E-ink: TRMNL, TRMNL X, ESPHome displays (reTerminal E1001, Waveshare 7.5") | Server-drawn images | Beta |
| Small ESP32 touchscreens: Guition ESP32-S3-4848S040, Sunton ESP32-8048S043C, ESP32-2432S028R ("cheap yellow display"), M5Stack Tab5 (first revision) | An ESPHome (LVGL) config Homeframe writes: [a room remote](docs/ESP32-SCREENS.md) | Beta: checked by ESPHome, not yet run on a real board |
| Amazon Fire tablets and Fire TV (Fire OS 7 or later) | The tablet app and the TV app, installed by hand, as apps you open; no doorbell over other apps on a Fire TV without one ADB command ([Fire tablets](docs/TABLET-APP.md#fire-tablets), [Fire TV](docs/ADD-A-TV.md#fire-tv)) | Not yet tested by us on real Fire hardware, testers wanted: [tell us how it went](https://github.com/homeframe/homeframe/issues/91). Older Fire devices and Vega OS sticks cannot run the apps |
| Apple TV | — | Not supported yet: an app is in development |

The server runs on x86-64 or ARM64 with Docker, or as a Home Assistant add-on.
What to buy, and what is tested: [docs/help/hardware-guide.md](docs/help/hardware-guide.md)
and [docs/HARDWARE.md](docs/HARDWARE.md).

## Is it for you?

**A good fit** if you have, or want, more than one screen: a wall, a kitchen tablet, the TV, phones. It also fits a family that wants a calendar and chore screen on hardware it owns, and doesn't mind running a small server at home.

**Something else may fit better** if you want one tablet showing dashboards you built (keep Home Assistant's), a finished calendar display you buy and plug in, a smart display with a voice assistant built in, or only a photo frame.

**Where it stands.** Homeframe runs every day on the walls, tablets, phones and TVs of the household it was built in. It is at **0.x**: expect rough edges outside that setup, and please report them. Features marked **beta** in the admin have not yet run for weeks on real devices. One developer maintains it. Everything is local and Home Assistant stays the source of truth, so your house keeps working without Homeframe.

The longer version, with what each alternative does better: [How Homeframe is different](docs/COMPARE.md).

## How it fits together

```
  Home Assistant ◄──── one connection ────┐
  Frigate, Music Assistant, Immich, … ◄───┤  (all optional)
                                          │
                                   Homeframe server  (Docker or HA add-on)
                                          │
     ┌────────────┬──────────────┬────────┴─────┬────────────┬─────────┐
  Raspberry Pi  tablet app    phone / any     Android TV    e-ink    /admin
                              browser         (TV app)
```

- Only the server talks to Home Assistant. Its token is stored encrypted on the
  server and never reaches a screen or a browser.
- Each screen has its own key, which you can revoke from the admin.
- Screen software is signed by your server and checked before it installs.
- Everything runs in your home: no cloud, no account with us, no telemetry.
  The server talks only to the services you configure, plus (unless you turn
  it off) one request a day to GitHub for the newest release, which carries
  nothing about your home.

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/PRIVACY.md](docs/PRIVACY.md) and [SECURITY.md](SECURITY.md).

## FAQ

**Home Assistant's own dashboards are free and getting better. Why this?**
They are, and Homeframe uses Home Assistant for everything. Homeframe adds what sits around a dashboard: it looks after a house full of screens (backlight, wake, updates, health), gives the TV a home screen, draws for e-ink, and brings the family's calendar, chores and meals. It is a screens layer on top of Home Assistant, not a replacement.

**Another server to run?**
One Docker container or one add-on. Screens already running a kiosk app are adopted as they are.

**Is sideloading onto my TV risky?**
The guide checks every step, your usual Google TV home screen stays installed, and **Restore Google home** undoes it in one click. The app comes from your own server, signed with the project's release key.

**Is it in my language?**
US and British English, Arabic, and German and Swedish (machine-drafted), and on the screens Chinese and Japanese too (machine-translated). Every word lives in a catalog, so a new language needs no code: see [docs/TRANSLATING.md](docs/TRANSLATING.md) and [#25](https://github.com/homeframe/homeframe/issues/25).

## Documentation

The documentation site is at **https://homeframe.github.io/homeframe/**,
built from [docs/](docs/):

| I want to… | Read |
| --- | --- |
| Try it without installing | [docs/DEMO.md](docs/DEMO.md) |
| See how it differs from what I have | [docs/COMPARE.md](docs/COMPARE.md) |
| Install the server | [docs/INSTALL.md](docs/INSTALL.md) |
| Choose what to set up | [docs/INSTALL-PATHS.md](docs/INSTALL-PATHS.md) |
| Add a wall screen, tablet or browser | [docs/ADD-A-SCREEN.md](docs/ADD-A-SCREEN.md) |
| Keep the kiosk app a tablet already runs | [docs/ADOPT-KIOSKS.md](docs/ADOPT-KIOSKS.md) |
| Add an Android TV | [docs/ADD-A-TV.md](docs/ADD-A-TV.md) |
| Add an e-ink display | [docs/E-INK.md](docs/E-INK.md) |
| Use it with Home Assistant (add-on, integration) | [docs/HOME-ASSISTANT.md](docs/HOME-ASSISTANT.md) |
| Use it without Home Assistant (calendar links, weather, photos) | [docs/STANDALONE.md](docs/STANDALONE.md) |
| Back up, or move to a new server | [docs/BACKUP-AND-RESTORE.md](docs/BACKUP-AND-RESTORE.md) |
| Upgrade, or go back a version | [docs/UPGRADE.md](docs/UPGRADE.md) |
| Get help with a dependency (Frigate, MQTT, Music Assistant…) | [docs/help/](docs/help/index.md) |
| Go further: my own tiles, rules, the API and AI assistants | [docs/POWER-USERS.md](docs/POWER-USERS.md) |
| Write a tile of my own | [docs/CUSTOM-TILES.md](docs/CUSTOM-TILES.md) |
| Write a game for the family's phones | [docs/GAME-PACKAGES.md](docs/GAME-PACKAGES.md) |
| Drive the screens from a script, a webhook or an assistant | [docs/AUTOMATION-API.md](docs/AUTOMATION-API.md) |

## Contributing

Bug reports, device reports, fixes, themes and translations are all welcome:
[CONTRIBUTING.md](CONTRIBUTING.md) explains how to run it locally and which
checks to run. Please read the [code of conduct](CODE_OF_CONDUCT.md), and report
security problems privately ([SECURITY.md](SECURITY.md)). Versions follow
[semantic versioning](docs/VERSIONING.md); what changed is in
[CHANGELOG.md](CHANGELOG.md).

## Verifying downloads

Raspberry Pi and mini PC images are signed. The image-signing key's
fingerprint is `62655b598fe7d5081fd2b8a7658ce0e500a9bac885ae892ea2755c246ce55ba7`; see
[Checking a download](docs/help/images.md).

## Support the project

Homeframe is free and open source. If it makes your home nicer, you can
[buy the project a coffee on Ko-fi](https://ko-fi.com/homeframe). Thank you!

## License

Open source under the Apache License 2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
For the projects Homeframe builds on and their licenses, see
[docs/LICENSING.md](docs/LICENSING.md).
