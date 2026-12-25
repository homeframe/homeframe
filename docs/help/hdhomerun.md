# HDHomeRun: antenna channels

An [HDHomeRun](https://www.silicondust.com/) is a TV tuner on your home network: plug an antenna into it and any device in the house can watch the free over-the-air channels. Homeframe shows those channels next to your own [Tunarr](tunarr.md) channels, so live TV is in one place: the antenna's first, then the house's own.

## What it adds

- **Antenna channels in the Live TV row** on the TV home screen, before your Tunarr channels, each with its number (7.1), its name, what is on now and what comes next. The TV plays a channel straight from the tuner. (The Homeframe TV app does not show the antenna group yet.)
- **The On TV now tile** lists the antenna channels under "Antenna" and your Tunarr ones under "Your channels". Tap a channel, then a TV, and it comes on there.
- **Sports cards say the channel.** A game on CBS says "CBS 7.1" when your antenna gets CBS on 7.1. See [Networks for sports](#networks-for-sports).

## Set it up

1. Set up the tuner with SiliconDust's own HDHomeRun app first, and let it scan for channels there. Homeframe never scans for channels and never changes the tuner's settings.
2. In Homeframe: **Settings → Connections → HDHomeRun**. Press **Find on the network**, then pick your tuner. If nothing is found, type the tuner's address: the address its own page opens at, shown in the HDHomeRun app. Homeframe asks the tuner who it is and only saves the address when it answers.
3. Press **Test**: it says how many tuners it has and how many are free right now, how many channels, and whether the guide answers.
4. The Live TV row is on for every TV. Turn it off for one TV under **Screens → the TV → Extras**. For the tile: **Rooms → a room → Tiles & scenes**, and add **On TV now**.

The TVs play the channels straight from the tuner, so the address must be one the TVs can reach too.

**Find on the network** asks SiliconDust which tuners have reported from your home's internet address, and also tries the tuner's usual name on a home network (`hdhomerun.local`). Each tuner found is asked for its details before it is offered. Tuners usually announce themselves on the network by broadcast too, but a broadcast does not reach a server in a container or on another part of the network, so Homeframe does not rely on it.

## The guide

What is on now and next comes from SiliconDust's free guide, which covers the next few hours. Homeframe reads it about every 15 minutes, with the tuner's own guide key. The key is read from the tuner each time and is never kept, logged or shown. If the guide does not answer, the channels still show, by name and network. To turn the guide off, clear **Show what is on now and next** on the HDHomeRun card: no request then goes to SiliconDust.

## Channels Homeframe leaves out

- **Encrypted channels.** Some ATSC 3.0 (NextGen TV) stations are encrypted (DRM). Only SiliconDust's own app can play them, so Homeframe leaves them out. **Test** says how many.
- Other ATSC 3.0 channels use HEVC video and AC-4 sound, which many TVs cannot play. They are listed, but each one usually also broadcasts on an older channel number (7.1 next to 107.1), and that older one is the one sports cards point at.

## Networks for sports

Under **Networks for sports** each broadcast network (ABC, CBS, FOX, NBC and more) shows the antenna channel it is on. The guide fills these in: it says which network each station carries, and Homeframe picks the lowest channel number that plays on any TV. Change any that are wrong, or pick **Not on the antenna**. A game whose broadcaster is a local station by name (for example a station's call sign) finds that station too.

## One tuner per TV that is watching

Each TV watching an antenna channel uses one of the tuner's tuners (a FLEX 4K has four; a DVR recording uses one too). When all of them are in use, another TV cannot start a channel until one is free. Reading the channels and the guide uses no tuner.

## Common problems

- **"The tuner is not answering"**: check the address in a browser on the same network; the tuner's own page should open.
- **"That address answered, but not as an HDHomeRun"**: the address is another device's. Use the one the HDHomeRun app shows.
- **No channels**: the tuner has not scanned yet. Scan in SiliconDust's HDHomeRun app, then wait 15 minutes or press Connect again.
- **Channels with no "now" or "next"**: the guide is off, or not answering right now. Press **Test** to see which.
- **A channel will not play on a TV**: all the tuners may be busy (Test says how many are free), or the TV cannot play that channel's video: try its older channel number.
