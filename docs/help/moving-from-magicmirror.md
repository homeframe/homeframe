---
keywords: [moving from MagicMirror, switch from MagicMirror, MagicMirror2, magic mirror, smart mirror, replace MagicMirror, config.js]
---

# Moving from MagicMirror²

How to get a MagicMirror² screen's calendars, weather and photos onto a Homeframe screen. There is no import: Homeframe doesn't read `config.js` and doesn't run MagicMirror² modules. The settings you copy are few.

*What this page says about MagicMirror² is from [its documentation](https://docs.magicmirror.builders/), read on January 2, 2027.*

## Is it a good swap for you?

MagicMirror² is made to be built on: you choose modules, place them, and can write your own. If that is the fun of it, stay. Homeframe has a fixed set of tiles in rows, and you don't edit files. In return it has chores, lists, people, touch controls and TVs, and it looks after the screens for you.

**If your screen sits behind a mirror**, think twice. The screen shines through the glass and the rest stays a mirror, so the page should be light words on black. Homeframe's boards have backgrounds and cards, and none of its looks is made for a mirror.

## What becomes what

These modules are installed with MagicMirror² (the Hello World example is left out):

| Module | In Homeframe |
| --- | --- |
| Clock | On every board; more in [Clock faces](clock-faces.md) |
| Calendar | [Calendars](calendars.md). The `url` of each calendar works as a [calendar link](calendar-links.md) |
| Weather | [Weather](weather.md), from Home Assistant, Open-Meteo or a [service you choose](weather-providers.md) |
| Compliments | The family note, or a message to one screen. Homeframe has no lines that change by the time of day |
| Alert | [What Homeframe does on its own](../MOMENTS.md): the doorbell, alerts and messages |
| News feed | Nothing. Homeframe has no news tile |

For a third-party module, look for the same thing among the [features](choosing-your-features.md). If a module shows a web page, the board can often show that page too ([Web pages on a board](web-pages.md)).

## What to copy from config.js

Open `~/MagicMirror/config/config.js` and keep a copy of the file. From it you need:

- **Each calendar's `url`.** A calendar with an `auth` block needs a user name and password: add it as [CalDAV](caldav.md) if its server offers that. Homeframe reads a plain link only from the internet, without a password.
- **`excludedEvents`.** Plain words can go under **Design → Look → Calendar**, which hides events that contain them.
- **The weather module's provider and API key**, if Homeframe has that service. With [Open-Meteo](weather-open-meteo.md) you need only your town.

## Set it up

Homeframe has two parts: a server, and screens that show what the server sends. The server can run on any always-on computer with Docker, or as a Home Assistant add-on ([which install is for me](install-paths.md)).

1. Install the server and do the guided setup: weather, calendars, people.
2. **Try it before you touch the Pi.** Open `http://<server>:8080/pair` on a tablet or laptop and [add it as a screen](../ADD-A-SCREEN.md). Arrange the board until you like it.
3. **Then the Pi.** The simplest way is a new memory card with the [Homeframe image](raspberry-pi-imager.md). Keep the old card: put it back, and the mirror is as it was.

To keep the card, the install line also works on 64-bit Raspberry Pi OS. Stop MagicMirror² from starting by itself first, so the two don't fight over the screen ([Raspberry Pi](raspberry-pi.md) says what the installer changes). See there, too, which Pi models do well.

If MagicMirror² and the Homeframe server share a computer, one needs another port: both use 8080 unless you change it.

## What Homeframe doesn't do

- Run modules, or custom CSS. Its own [custom tiles](custom-tiles.md) are in beta and work differently, so a module would have to be written again.
- Place things anywhere on the page. Tiles go in rows; you can order, size, pin and hide them.
- Show news headlines.
- Run without a server. One Pi can be the server and another the screen.
