# The Homeframe app for Apple TV

> **In TestFlight beta; App Store review is pending.** The app is in a closed
> TestFlight beta. There is no public link yet: ask in the project's GitHub
> issue for the Apple TV app to get an invite. You can also build it from the
> source (`ios-app/`). The TV app you can use today is the one for Android TV
> and Google TV: see [Add a TV](ADD-A-TV.md).

A native app for Apple TV (tvOS 17 or later), driven with the Siri Remote. It
pairs with the server by a code, the way the Android TV app does, and the
admin lists it beside the other TVs as an Apple TV.

## What an Apple TV cannot do

Read this first: an Apple TV is a more limited Homeframe screen than an
Android TV, and no later version can change these.

- **No doorbell over what you are watching.** tvOS does not let an app draw
  over another app. The Android TV app shows the doorbell camera on top of a
  show; on an Apple TV the doorbell, alerts and messages appear only while
  Homeframe is the app on screen.
- **Connected only while it is open.** tvOS stops an app soon after you leave
  it. The admin then shows the Apple TV as asleep ("Homeframe isn't open on
  it"), not as a fault, and anything sent to it waits for nothing: it is not
  delivered later.
- **No TV time limits on other apps.** The Android TV app counts a kid's
  minutes in any app and locks their apps when time is up. An Apple TV app
  cannot see which app is on screen or stop one, so on an Apple TV TV time
  for kids is the picker, the time left and a grown-up's PIN, inside
  Homeframe only ([how](help/chores.md#on-an-apple-tv)).
- **It can't start a show in another app.** An Apple TV app opens another
  only by a link that app registered. Jellyfin's tvOS app (Swiftfin) opens a
  title only by a link with the server's and user's ids, which Homeframe's
  rows don't carry; Emby for TV opens no title by link yet; Twitch documents
  its links for phones only. So the Watch screen's posters open Jellyfin or
  Emby on its home, and a Twitch channel is tried by its link, then Twitch's
  home. Without the app, the TV says to install it.
- **It is not the home screen.** The Android TV app replaces the TV's home
  screen and starts your other apps. On an Apple TV, Homeframe is one app
  among the others.
- **The server cannot install it, update it, wake the TV or switch it off.**
  There is nothing like ADB. The app will come from the App Store, and the
  admin says so instead of offering those buttons.
- **No web pages.** tvOS has no web view, so every screen is drawn by the
  app. Boards made for wall screens do not appear on an Apple TV.

## What the first version does

- **Home.** The time and date, the weather (in the house's units: °F or °C
  as the house chose, else as the TV's language has it, like the other
  screens), the next events on the calendar,
  who is home and which doors are open, what the room's speaker is playing,
  and tiles for the room's lights, its scenes and the other screens.
- **Lights and scenes.** The room's lights switch on and off, with buttons to
  dim and brighten; scenes and the quick actions set for the TV in the admin
  run from the home screen.
- **Cameras.** A grid of the cameras, and one camera full screen. The grid is
  **still pictures, refreshed** about every 4 seconds. One camera full screen
  is **live video** when the server offers it: the server repackages the
  camera's go2rtc stream as HLS (the video copied as it is, no sound, a few
  seconds behind), because tvOS plays neither RTSP nor WebRTC. The server
  needs `ffmpeg` for that (the Homeframe image has it). Until the first frame,
  and whenever live video does not start or stops, the screen shows the still
  picture refreshed every second and says so, then tries live video again
  half a minute later. A house without Frigate gets Home Assistant's cameras:
  their pictures and their live video (Home Assistant's own HLS, with sound)
  come through the server, and a camera Home Assistant cannot stream stays on
  still pictures. A TV gets live video only for the cameras it shows.
  A TV whose profile has no cameras (a Guest TV) is sent none, and the server
  refuses it every camera picture, event and stream.
- The app reaches the server and Frigate over plain HTTP by IP address or by
  hostname (App Transport Security allows any address for this app).
- **Music.** What is playing, play and pause, next and previous, and the
  volume. With Homeframe's music mode it shows the full-screen player, with
  shuffle, repeat and the rooms the music plays in. The music screen
  searches the Music Assistant library and plays a result or adds it to the
  queue; the queue screen plays a song now or next, moves, removes or clears. The Siri Remote's
  Play/Pause button works on these screens.
- **The morning brief.** The greeting, the weather, today's events and the
  rest of what the brief carries, when opened from the home screen or sent
  from the server.
- **The Top Shelf.** With Homeframe in the top row of the Apple TV Home
  Screen, the shelf shows what is playing, the next events and the cameras'
  last pictures **as the app last saw them**. tvOS gives the shelf no way to
  keep a connection to the house, so it is as old as the last time the app
  was open, and each camera picture carries its time.

- **TV time for kids.** On a TV set to ask who's watching, the home screen shows who is watching and their time left, and opens the picker (photos, a kid's own PIN, Grown-up with a grown-up's PIN). The heads-up and time's up show while Homeframe is open, and a grown-up's PIN adds TV or console minutes or lets a kid watch before the chores. **It counts nothing and locks no app**: tvOS doesn't let one app see another. See [TV time for kids on an Apple TV](help/chores.md#on-an-apple-tv).

- **Guest Wi-Fi.** On a TV set to show the guests' Wi-Fi (or a Guest TV), a
  home tile opens the code a phone's camera joins with, the network's name,
  and the password in words where the house allows it (not on a Kid or Guest
  TV unless the house says so; the server decides). The card is asked for
  when the screen opens, so the password is never in the TV's config.
- **The air line.** The At home card says the air, pollen or UV when the TV's
  info card is set to show the air.
- **Named pages.** A room board with two named pages or more shows their
  names as tabs over the home screen's tiles, and the picked page's tiles
  beside them. Menu on a later page shows the first again, and a later page
  goes back to the first a minute after the focus leaves the row, or when the
  home screen is left.
- **Watch.** With Jellyfin's and Emby's rows or Twitch's Live now on for the
  TV, a Watch tile opens the followed channels live now and each server's
  New, Continue watching, Next up and Favorites. Select opens the app (see
  above for how far). Guest mode hides them, as on Android TV.
- **Games.** With Games turned on for the house, a Games tile opens the
  shared game screen: pick a game and its choices, phones join by the code
  on the TV, and the TV shows the questions, the drawing and the scores, as
  a wall does. tvOS has no web view, so the Apple TV draws that screen
  itself from the game's own states; the words are the web screen's. Where
  the house counts games as TV time, a TV that asks who's watching asks
  first, and a kid whose time is up gets the time's-up screen instead.

Not in this version: changing anything about a camera, the photo screensaver, intercom, voice, and
the sensors' details beyond people and doors.

## Setting it up

1. Open Homeframe on the Apple TV. It looks for the server on the network; if
   it does not find it, type the server's address.
2. The TV shows a code. In the admin, under **Screens**, the Apple TV appears
   in the waiting list as "The Homeframe app (Apple TV)": choose its room.
3. The TV shows the home screen. **Settings** on the TV shows the server and
   the room, and has the button that unpairs it.

The TV reaches the server on the TV port (8520 unless `HOMEFRAME_TV_PORT`
changes it), the same one Android TVs use.

## How proven it is

- Unit tests cover the app's logic against fake servers, and run with the
  iPhone and iPad app's tests (`ios-app/scripts/test.sh`).
- The app was paired by code with a demo server in the tvOS 26 simulator and
  driven with the simulator's remote: the home screen, a light switched and
  dimmed through the server, the cameras, the speaker paused from the remote,
  the morning brief and the Top Shelf. Music mode was driven against a
  stand-in for the server's TV listener, because the demo has no music
  server.
- The unit tests pass in the tvOS 17.5, 18.5 and 26.2 simulators (the
  server's no-camera reason by its key, 12-16: tvOS 17.5 and 26.2).
- Music search and the queue were driven with the simulator's remote against
  a stand-in for the server (no real Music Assistant).
- Live camera video was run in the tvOS 26.2 simulator against a demo server
  with a test stream: the server answered the playlist and segments, the
  player took the stream and fetched segments steadily, but **the simulator
  never moved the picture** (the same for a reference HLS server, so it is
  the simulator, not this stream), and the app went back to stills as it
  should. Moving live video is unproven until a real Apple TV.
- TV time for kids (12-29) was driven with the simulator's remote (tvOS
  26.2) against a stand-in for the server's TV socket
  (`ios-app/tools/tv-standin.py`): a kid's PIN, a wrong PIN, a grown-up's
  PIN adding 15 minutes, and the picker in Arabic. Not against a real server.
- Guest Wi-Fi, the air line, named pages and the Watch screen (12-29) were
  driven with the simulator's remote (tvOS 26.2) against the same stand-in,
  in English and Arabic; the code was read back by Core Image's QR reader in
  the unit tests. Opening Jellyfin, Emby or Twitch is untried: the simulator
  has none of them, so only "install the app" was seen.
- Games (12-31) were driven with the simulator's remote (tvOS 26.2) against
  the stand-in (`tv-standin.py <port> games`): the pick, a game's choices,
  the lobby's code, a trivia question, the reveal, the scores and a drawing.
  Not against a real server's games, and no phone joined.
- **Nothing is proven on a real Apple TV**, with a real Siri Remote, on a real
  network or against a real house. Signing and the App Store are untried.

## For developers

The app is the `HomeframeTV` target in `ios-app/Homeframe.xcodeproj`, with a
Top Shelf extension (`HomeframeTVTopShelf`). It shares the pairing and
networking code with the iPhone and iPad app (`ios-app/Common`). Build
commands, the folders and the debug arguments are in
[ios-app/README.md](../ios-app/README.md#the-apple-tv-app).

To the server it is a TV: `POST /api/pair/start` with `kind: tv` and
`platform: tvos`, then the TV socket (`/api/tv/ws`) with `platform: tvos` in
its hello. The server keeps the platform (`backend/homeframe/tv/platform.py`)
and leaves out everything that needs ADB.
