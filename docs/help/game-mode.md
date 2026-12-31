# Game mode and playing now

Homeframe can tell when someone is gaming, and do something with it:

- **Playing now**: "Robin is playing Astro Bot on the PS5" on the walls, the People sheet (walls and phones) and the admin's TV page.
- **Game mode**, per TV: when a console in that TV's room turns on, the lights dim, an HDMI switch moves to the console, and alerts that can wait are held off the TV. When the game stops, everything is put back the way it was.
- **Rules** that start when a game starts or stops, with the console and the game to narrow them.

It's off until you turn it on. An update never turns it on. It's beta: it hasn't yet run with a real console in a real house, so please report anything odd on GitHub.

## What you need

Home Assistant, and the consoles set up for console time, under **Household → Chores → Screen time → Consoles** (see [Chores the house knows about](chores.md)). Each console is read through what Home Assistant already has for it, with no change to the console itself:

- **PlayStation 5**: the PlayStation Network integration or the PS5 MQTT bridge. Their media player or activity sensor says the console is on, and usually the game's name.
- **Xbox**: the Xbox integration's media player, which names the game.
- **Nintendo Switch**: the smart plug it charges from, or its dock's plug, read by its power. The Switch's own integrations don't name the game, so playing now says "The Switch is on".
- **A gaming PC**: its smart plug's power, with **Game name from** set to the Steam integration's sensor for that player (its `game`).

The game's name is read from the console's entity (`media_title`, Steam's `game`, the PS5 bridge's `title_name`), or from the entity picked under **Game name from** on the console's form. A console with no such integration still counts as on, just without a game.

A console counts as stopped once it has been off for about 45 seconds, so a power reading that dips for a moment doesn't end the game. Home Assistant losing the console's integration ("unavailable") isn't off: the game goes on for up to five minutes without news.

## Turn it on

1. In the admin, open **Features** and turn on **Game mode and playing now**.
2. Set up your consoles under **Household → Chores → Screen time → Consoles**, if you haven't already. Each console's room decides which TV's game mode it starts.

## Playing now

Each console being played gets a line: who is playing (the console's player, or whoever was picked on the chore chart), the game if the console names it, and since when.

Who sees what:

- A **Guest** screen never shows it.
- A **Kid** screen shows the consoles and the games, without anyone's name.
- A kid signed in on their own phone sees only their own play.
- Everyone else sees all of it.

## Game mode on a TV

Open the TV under **Screens**, then its **Buttons** tab and **Game mode**, and tick **Use game mode on this TV**. It's off for every TV until you do.

- **Consoles**: pick none for any console in this TV's room, or pick the ones that are plugged into this TV.
- **Lights to dim**, and the percent to dim them to (0 turns them off). Only lights that are on are dimmed; a light that is off stays off.
- **HDMI switch**: a switch or sync box whose input shows up in Home Assistant as a select (a Hue Sync Box's HDMI input, for example), or a media player with sources. Type **The console's input** exactly as Home Assistant lists it.
- **Hold alerts that can wait**: on by default. While a game is on, alerts such as a finished washer wait, and show on the TV once the game stops, if they are still up. Urgent alerts (the doorbell, smoke, a leak, or anything raised as an alert or critical) always show, and so does console time's "5 min of console time left": it's about the game being played.

### What "put back" means

Before the scene, Homeframe writes down what is there: each light's brightness and color, and the switch's input. That record is kept on the server, so a restart in the middle of a game still puts things back.

When the game stops, each thing is put back only if it is still the way game mode left it. If somebody turned a lamp back up or moved the switch to the cable box during the game, that is left as they set it. Nothing is guessed.

Two TVs in one room can share lights: the first one to start a scene puts them back.

## Rules

In **Rules**, pick **A game starts** or **A game stops**, then the console (or any console) and, if you like, part of the game's name, in any case ("minecraft" matches "Minecraft Legends").

An alert, a note or a message can say `{console}`, `{game}` and `{person}`, such as "{person} is playing {game}". A script given as the action receives `console`, `console_id`, `game`, `person` and `room` as its variables.

A game starts once its name is known, or after about 20 seconds without one. Switching games in the same session is the last game stopping and the new one starting.

## If something is off

- **Playing now never shows a console**: check that the console is set up under Consoles and that its entity says it's on in Home Assistant (a power sensor needs its watts above the line you set).
- **No game name**: the console's integration doesn't give one. Try **Game name from** with another entity that does.
- **The lights didn't come back**: look at the TV's game mode and the audit trail (**Settings → Activity**, `game_mode.on` and `game_mode.off`). A light changed by hand during the game is left alone on purpose.
