# Tunarr: live TV channels

[Tunarr](https://tunarr.com/) makes 24/7 live TV channels out of your own Plex, Jellyfin or Emby library: a channel of cartoons, one of old films, one that plays a show in order. Homeframe shows them like live TV.

## What it adds

- **A Live TV row on the TV home screen.** One card per channel: its number and name, what is on now with a thin bar for how far in it is, and what comes next. Press OK and the channel plays full screen in the Homeframe TV app. Up and Down (or the remote's channel keys) change channel; Back goes home.
- **A guide.** The first card in the Live TV row opens a guide: the channels as rows and the next three hours across, in half hours, with a line at the time now. Move around it with the remote and press OK on a program to watch that channel. While a channel plays, the remote's Guide or Menu button opens it too.
- **Channel logos.** A channel with its own icon in Tunarr (Tunarr → the channel → Properties → Icon) shows it on its card; one without shows its initials. The TV fetches each logo from Tunarr once and keeps it.
- **The TV says it is watching.** While a channel plays, the TV's Activity in Home Assistant is "playing" with the program's name, like any other video, and screens that would take over the TV (the morning screen, the slideshow) wait for it.
- **Sound every TV can play.** Movies often have Dolby TrueHD or DTS sound, which most TVs can't play, and Tunarr's direct mode passes each movie's own sound on. So Homeframe changes only the sound, as the channel plays: each program comes out with Dolby Digital (AC-3) 5.1 sound, or stereo for a stereo program, and the picture as it is. See [Sound conversion](#sound-conversion).
- **An On TV now tile** for a room's board on wall screens, tablets and phones. It lists the channels and what is on; tap one, then a TV, and it comes on there (the same chain as [Watch on TV](plex.md): the TV wakes and plays the channel in the Homeframe app).

## Channels cost nothing until someone watches

A channel is a schedule, not a running stream. Tunarr only starts working (reading the file and, if needed, converting it) when a TV plays a channel, and stops when nobody is watching it any more. Ten channels nobody is watching use no processor, graphics card or extra memory.

Homeframe itself only reads Tunarr's guide: about once a minute, and again just after a program ends, so the cards turn over on time. That is a few small requests, for every TV and screen in the house together.

## What to install, and where

1. Install Tunarr ([Tunarr's docs](https://tunarr.com/)) and connect it to your Plex, Jellyfin or Emby server there. Make a channel or two in Tunarr.
2. In Homeframe: **Settings → Connections → Tunarr**, with Tunarr's address (for example `http://tunarr.local:8000`, the address its web page opens at, without `/web`). Homeframe asks Tunarr for its version and only saves the address when Tunarr answers.
3. The Live TV row is on for every TV once Tunarr has channels. Turn it off for one TV under **Screens → the TV → Extras**, or on the TV under Settings.
4. The rows on the TV's home screen are Plex, then Live TV, then the apps. Change the order for one TV under **Screens → the TV → Extras → Order of the home screen's rows**, or on the TV under Settings → Row order.
5. For the tile: **Rooms → a room → Tiles & scenes**, and add **On TV now**.

The TVs fetch the channels' logos from Tunarr, and with sound conversion off they play the channels straight from Tunarr too, so the address you give must be one the TVs can reach, not a name only the server knows (a container's name, `localhost`).

## Sound conversion

**Settings → Connections → Tunarr → Convert channel sound so every TV can play it** is on once Tunarr is connected. A TV then plays a channel through Homeframe: Homeframe reads each program from Tunarr and changes only its sound to Dolby Digital at 640 kb/s (5.1 stays 5.1, 7.1 folds down to 5.1, stereo stays stereo). Every program is converted, whatever its sound was, so the TV gets the same kind of sound all day even as the movies change.

- **What it costs.** The picture is copied, not re-encoded, so it is light: on an 8-core home server one 4K movie with 7.1 TrueHD took about 15% of one core (most of that is moving the 4K picture), and a 1080p movie about 4%. Homeframe runs it at a low priority, so voice and the screens always come first.
- **How many at once.** Up to 4 TVs at once. A fifth TV plays the channel straight from Tunarr instead, with the movie's own sound, and the server's log says so (`live_sound_full`).
- **Nothing runs while nobody watches.** One conversion per watching TV, which ends the moment the TV changes channel or stops.
- **Turned off,** the TVs play the channels straight from Tunarr again, sound as it is.
- **The server needs ffmpeg.** The Homeframe container and add-on have it. Installed another way without ffmpeg, the setting says so and the TVs play straight from Tunarr.
- **Antenna channels are not converted.** Their Dolby Digital plays on every TV. ATSC 3.0 stations use AC-4, which ffmpeg can't decode either, so those stay as they are ([HDHomeRun](hdhomerun.md)).

## How Homeframe finds it

Homeframe reads Tunarr's version (when you save, and when you press Test under Settings → Integrations), its channel list and its guide. A channel hidden from Tunarr's guide (stealth) is left out. Nothing needs a sign-in: Tunarr has none by default.

## Common problems

- **"Tunarr is not answering at that address"**: check the address and port in a browser on the same network. The default port is 8000.
- **"That address answered, but not as Tunarr"**: the address is another service's. Use the one Tunarr's web page opens at, without `/web`.
- **No Live TV row**: Tunarr has no channels yet, or the row is off for that TV (Screens → the TV → Extras). A Guest TV does not show it.
- **A channel stays on "Tuning in…"**: the TV cannot reach Tunarr's address, or Tunarr cannot read the file from your media server. Open the channel in Tunarr's own web player to check.
- **The tile offers no TV**: a channel can only be put on a TV that runs the Homeframe TV app.
- **A movie channel plays with no sound**: check that [Sound conversion](#sound-conversion) is on. With it off, a movie keeps its own soundtrack, and many TVs can't decode Dolby TrueHD or DTS; Dolby TrueHD can't be read out of Tunarr's direct stream at all. If more than 4 TVs watch at once, the fifth plays with the movie's own sound.
