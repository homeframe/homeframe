# Speakers

Speakers in Home Assistant let alarms ring on a speaker, give the TVs resume and pause buttons, and show what is playing on screens.

## Do you need it?

Optional. Alarms ring on screens without one.

## What to install, and where

Add your speakers to Home Assistant: [Sonos](sonos.md), [Google Cast](https://www.home-assistant.io/integrations/cast/), AirPlay devices, or [Music Assistant](music-assistant.md) players. Put each in its room's area.

For alarms on speakers, also add the server's local IP address under Settings → Network: see [An address speakers can reach](speaker-address.md).

## Push to talk

On a wall or a tablet, open the house menu and choose **Talk on speakers**. Pick one or more speakers (the room's own is picked to start with), then hold **Hold to talk**, say what you want to say and let go. It plays on the speakers you picked: Music Assistant speakers play it as an announcement, turning down what is playing and picking it up again after. A message can be up to 20 seconds long. It is kept only until it has played, then deleted.

It is offered on grown-ups' screens only: a Kid or Guest screen does not show it, and the server refuses it there too. The screen needs a microphone its browser can use (a page served over HTTPS, or the Homeframe app), and the speakers need the server's local address (see [An address speakers can reach](speaker-address.md)).

## How Homeframe finds it

Every `media_player` entity in a room. Where a room has a Music Assistant player, Homeframe prefers it.

## Common problems

- **The alarm rings on the screen but not the speaker**: the server has no address the speaker can fetch the sound from. See [An address speakers can reach](speaker-address.md).
- **Talk on speakers says the speakers can't reach Homeframe**: the same address is missing. See [An address speakers can reach](speaker-address.md).
