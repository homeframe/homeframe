# Add a TV

## What the TV app is

On a TV, Homeframe is **Homeframe for TV**: an Android TV app that replaces the TV's home
screen. It shows your apps, the room's lights and speaker, cameras, the
calendar, a photo screensaver and messages sent to every TV, and it gets all of
it from the Homeframe server. The usual Google home screen stays installed and can
be put back at any time.

It is installed and updated from the server over the network using Android's
debugging connection (ADB), so you never sideload anything by hand.

Works with: NVIDIA Shield and other Android TV boxes, and Google TV
(Chromecast with Google TV, Google TV Streamer), on Android 9 or later. Amazon
Fire TV on Fire OS 7 or later can run it as an app you open, untested so far: see
[Fire TV](#fire-tv).

An app for Apple TV is in development and not released; it is a more limited
screen (no doorbell over what you are watching). See
[The Homeframe app for Apple TV](APPLE-TV.md).

## Before you start

1. **The TV port.** TVs talk to the server on port 8520, which the standard
   install opens already (`HOMEFRAME_TV_PORT` to change it).
2. **The TV app.** The add-on and the published Docker image have it inside:
   there is nothing to upload. Only a server you built from source has none:
   download the TV app's `.apk` from the
   [release page](https://github.com/homeframe/homeframe/releases/latest), then
   under **Screens → TV app** press **Upload APK** and choose it. (To build it
   yourself, see [tv-app/README.md](../tv-app/README.md).)
3. **Check the address the TVs are given.** Under **Settings → Network & sign-in**, the
   **TVs** section shows *This server, as the TVs reach it* — normally
   `http://<server's IP>:8520`. Save it if it is not saved yet. (The guide
   saves the suggested one for you when it can.) Optionally add a Home Assistant
   token there so a TV can still reach Home Assistant if the server is down
   (see [How a TV reaches Home Assistant](#how-a-tv-reaches-home-assistant)).

## The guide

**Screens → Add a screen → Add a TV.** About ten minutes with the TV's remote
in your hand. Each step names the exact menu items on the TV.

1. **Which room is the TV in?** — the room and a name. *Start from* can copy
   another TV's layout and apps.
2. **Which TV is it?** — *NVIDIA Shield or another Android TV*, or *Google TV*.
3. **Turn on Developer options** — on the TV, open *About* and select the
   *Build* line seven times.
4. **Turn on debugging**
   - Shield / Android TV: *Developer options* → *USB debugging*, then
     *Network debugging*.
   - Google TV: *Developer options* → *Wireless debugging* →
     *Pair device with pairing code*, and type the address and the six-digit
     code it shows.
5. **Find the TV's IP address** (Google TV: the *IP address & Port* on the
   Wireless debugging screen — not the one from the pairing box).
6. **Connect to the TV** — the TV asks whether to allow this computer: tick
   *Always allow from this computer* and press OK.
7. **Keep the connection** — **Keep it connected**, so the TV does not forget
   the server after a week.
8. **Install Homeframe** — saves the TV's current settings, installs the app
   (about a minute) and makes it the home screen.
9. **Waiting for the TV to check in** — done when it says the TV is set up.
   Press Home on the remote to see it.

Each TV then has its own page under **Screens** (layout, apps, the remote, and
**Restore Google home** to undo the install).

Wireless debugging takes a new port every time a Google TV restarts. Homeframe
follows it: when the port it knows is refused, it tries network debugging on
5555, then looks for the new port (at most every five minutes per TV), and
switches the TV to 5555, which keeps through a Wi-Fi drop until the next
restart. If it still can't reach the TV (Wireless debugging turned off, a
reset, another network), Diagnose says so; turn Wireless debugging back on, or
press **Connect again** under **Device → Install and manage** on the TV's page to pair
it again.

## Updating the app

A Homeframe update brings the TV app it was released with (on a server built
from source, upload the new `.apk` under **Screens → TV app**). Then press **Update when idle**
(each TV updates when nobody is watching and it is not on its morning screen)
or **Update all now**.

## The TV's page

Screens → the TV opens its page, laid out like a wall screen's: **Screens**
to go back, the TV's name and whether it is working, then five tabs.
**Look** has the layout, theme, text size, language, background and
screensaver. **Home screen** has the apps, the information card, what its
lines read and the extras (Plex rows, row order, bedtime). **Buttons** has the
room controls, cameras, one-press buttons and alerts while another input is
on. **Morning and night** has those two screens. **Device** installs and
manages Homeframe on the TV. The preview of the home screen sits beside the
fields (above them on a phone) and shows your changes before you save.

Changes wait for **Save**, which stays at the top of the page as you scroll,
with *Not saved* beside it while something is waiting. Moving between the tabs
keeps them; leaving the page asks first.

## What the server reads from Home Assistant

A TV's page fills these from Home Assistant until you set them yourself:

- **Speakers on the music card** — every Music Assistant player (and the Music
  Assistant server they are on, for search and the library).
- **"Ask the speaker" on the search screen** — on when the TV's room (its Home
  Assistant area) has a voice assistant.

Cameras show under the names set in **Settings → Connections → Camera names**, and
the bedtime dim follows the house's sleep state (**Design → Night**).

## The morning screen and the TV health check

Every morning at 7:45 the server looks back over the night and sends one Home
Assistant notification only if something went wrong: a crash, a TV that stayed
disconnected, an unwell panel. Two more checks are per TV, under **Morning
screen** on its page, and both are off until set:

- **Expected on mornings when this is on** — an entity (a workday sensor, say).
  On a morning it is on, the check-in says so if the morning screen never showed.
- **This TV should be off once the morning screen's time is up** — for a TV that
  Home Assistant turns off after its morning screen. The TV says how long the
  screen will stay up (two hours unless the `show_morning` command says
  otherwise); a quarter of an hour after that, a TV still on Homeframe's home
  screen or screensaver is reported. Each morning screen is judged after its own
  end, so one brought up late in the morning is checked late too.

**Screens → Device health** shows the latest check-in and each TV's day.

## The photo screensaver

A TV rests on the photos of its screensaver (**Design → Screensavers**), or of
its room's photos when the room has its own, by the same [photo rules](help/frames.md#photo-rules)
as the walls. The screensaver's **Transition (TVs)** is how one photo gives
way to the next on a TV: **Fade** (the default) or **Slide**, the next photo
coming in from the side and pushing the last one off. Nothing on a TV pans or
zooms by itself, so a screensaver saved with the old "Fade with a slow pan"
fades. With the TV's animations turned off (Android's accessibility settings)
a slide is a fade too. TV app 0.16.6 or later slides; an older app fades
whatever is chosen.

Two portrait photos share a landscape TV, side by side, each shown whole over a
soft, blurred copy of itself. The second is the next portrait among the few
photos coming up. One with none near it, and any other photo that would lose
much of its top and bottom to fill the screen, is shown whole the same way. A
child's drawing is always shown alone and whole. Where photos have captions
("On this day · 2021"), each of the two has its own at the foot of its half; a
clock at the bottom of the screen stands above them. This needs a TV app after
0.16.6; 0.16.6 and older show one photo at a time, cropped to fill the screen.

Beside other photo screens a TV need not change with them: **Change its photos
later by** on its page, or the room's **Spread pictures across the room's
Frames** ([Several Frames side by side](help/frames.md#several-frames-side-by-side)).

## The calendar and lists pages

Two pages of their own (#241), opened by the `show_calendar` and `show_lists`
commands, by voice: "show the calendar on the TV", "show the shopping
list on the TV" (see [Household actions by voice](HOME-ASSISTANT.md#household-actions-by-voice)),
and from the home screen: a calendar button and a lists button sit beside the
weather, next to Settings. Back returns to the home screen. The calendar
button shows when the TV has calendars chosen (not while guest mode hides
personal things), the lists button when its profile may read lists (not on a
Guest TV, as it comes).

- **Calendar**: a week, a column a day, from today; **Earlier** and **Later**
  page a week at a time and **This week** comes back. The highlight starts on
  **This week**. An event that spans days (a trip, a late show past midnight)
  is on each day it covers. It shows the calendars chosen for the TV (its `calendars`),
  without the events its hidden words hide, read the same way as the home
  screen's two-day summary: through the server, or with the TV's own token.
- **Lists**: the shopping list and the house's other lists (Homeframe's own
  and Home Assistant's to-do lists), the lists on the start side and the
  items beside them. OK on an item ticks it off, or back on. `show_lists`
  takes `list` in its data ("shopping") to open that one. The lists always
  come through the server, in either connection mode, because Homeframe's own
  lists live there and the server checks the TV's profile: a profile without
  lists (Guest, as it comes) is sent none, and a list the profile may not
  change is read only. A Kid TV, as it comes, may tick items off.

The **house guide** is a third page of the same kind: your own pages about the
house, read from Homedocs once it is connected
([House guide](help/homedocs.md)). Its button sits beside the lists button (not
on a Guest or Kid TV unless the house allows it there), and `show_guide` opens it, with `page` in its data ("water
leaks") to open that page.

An app older than these pages says nothing about them, and the server opens
its morning screen for the calendar, as before; it has no lists page.

## When something else is on the TV

A command that takes the whole screen (`go_home`, `show_morning`, `show_night`,
`show_weather`, `start_screensaver`, `show_calendar`, `show_lists`,
`show_guide`) waits while another app is playing
something, so an automation never takes a film away from someone watching it.
`force: true` in the command's data overrides that. Alerts, camera pop-ups,
`open_app` and `search` come up over anything, as before.

The morning screen is the one exception. If a video is playing and nobody has
pressed a button on the remote for 30 minutes, it was most likely left on
overnight: the TV pauses it and shows the brief. The video is not resumed
afterwards. If the remote was used in the last 30 minutes, someone is watching
and the brief waits. `unattended_minutes` in the command's data changes the
30. A TV whose key service is off can't see the remote, so it treats a playing
video as unattended.

Homeframe brings itself in front of other apps with the "Display over other
apps" permission (`SYSTEM_ALERT_WINDOW`), which setting a TV up over ADB grants.
Android 10 and later let an app holding it start its screens from the
background.

The TV answers every command, and the server logs the answer:

| Log line | Meaning |
| --- | --- |
| `tv_command_ack` | It was shown (or done). |
| `tv_command_held` | It waited for what was playing, and the line says why. |
| `tv_command_failed` | The TV tried, but Android kept the screen behind another app. The server then starts the screen itself over ADB (`am start`), which Android always allows from the shell. |
| `tv_command_unanswered` | No answer in 10 seconds. The server sends the command again. |
| `tv_command_fallback` | No answer the second time either. The server hands the command to the app over ADB (`am broadcast`). The app runs it under the same rules, so a film somebody is watching is still left alone. |

Only TV apps from 0.20 on answer. The server doesn't wait for older ones.

### Alerts while another input is on

Alerts come up over other apps on the Homeframe box, but not over another
HDMI input: a console, a cable box or a second streamer. On the TV's page,
under **Buttons**, **Alerts while another input is on** sends this TV's alerts somewhere else
while Homeframe isn't the picture. No console mods are needed.

How Homeframe knows:

- **An input entity (optional).** A Home Assistant entity that says what the
  TV shows, plus the values that mean another source. For example, the TV's
  `media_player` with its `source` attribute (`PlayStation 5`, `HDMI 2`), or
  an HDMI switch or sync box `select` read from its state. You can list
  Homeframe's own input instead, and then any other value counts as another
  source.
- **The TV and the app.** If the TV set is on (see *TV set's address*) but the
  Homeframe app is asleep or not connected, the TV is showing something else.
- If the TV is off, nobody is told. If the app is awake on Homeframe's input,
  the alert shows on the TV as usual and is sent nowhere else.

Where the alerts go: any Home Assistant `notify` entity or action (an LG
webOS TV's `notify.<tv>` shows a pop-up over any input), an announcement on a
speaker or voice assistant, a short light flash, and people's phones.
Urgent alerts always go to all of these. Urgent means the doorbell, smoke,
leaks, and any alert raised as `alert` or `critical`. Other alerts wait on
the TV, go to the phones, or show only as the pop-up, as you choose. The
speaker and the lights are only used for urgent alerts. Each target hears an
alert once, even when several TVs in the room have it.

- **Pop-up targets.** Pick from the list, which has both Home Assistant's
  notify entities and its notify actions (older integrations, such as LG
  webOS, offer actions rather than entities). Type one it doesn't list and
  press Enter: `lg_den` becomes `notify.lg_den`.
- **Text-to-speech engine.** When the speaker is a media player, pick the
  `tts` engine it speaks with. Left alone, it uses the first one Home
  Assistant has. A voice assistant speaks with its own voice.
- **Try it.** **Send a test** sends a short test to every target on the page
  right now, saved or not, the way an urgent alert would: the pop-up, the
  speaker, the lights and the phones. It's for admins only, is written to the
  audit log, and allows three tries a minute.

An alert that comes in while Homeframe is on screen is checked again every few
seconds while it's still up. If the TV switches to a console before the alert
clears, the alert still goes on to its targets, once. An alert the TV app missed
because it was offline goes to the TV again when the app reconnects, so a held
alert is waiting when you come back to Homeframe.

The pop-up and the spoken words are in the TV's language (its own, or the
house's). A doorbell ring says "Someone is at …" in that language. Alerts
written by you or by Home Assistant are said as they were written. With a
media player, Homeframe asks the text-to-speech engine for that language, and
the engine uses its own language if it doesn't have that one.

## How a TV reaches Home Assistant

Each TV's **Home Assistant connection** (in its settings) is one of two:

- **Through this server** (`ha_transport: "proxy"`): the TV asks the server over
  its own connection, and the server calls Home Assistant for it, checking the
  TV's profile on every call.
- **Direct, with the TV's own token** (`ha_transport: "direct"`): the TV talks
  to Home Assistant itself with the token from **Settings → Network & sign-in →
  TVs**. A TV set to go through the server also falls back to this when the
  server has been away for a minute.

A TV whose profile restricts anything (Kid, Guest, Simple) always goes through
the server, whatever this setting says: a direct call would skip the profile
check. It is handed no Home Assistant token when it is paired or installed, it
erases one it already holds, and it never falls back to direct. Switching a TV's
profile sends it the change at once; back on Adult, its own setting applies
again. See [Who may do what](PERMISSIONS.md#what-the-screen-shows).

## Fire TV

**Untested: testers wanted.** The project has no Fire TV. This section is
from Amazon's developer documentation and the app's code (the audit is in
[store/AMAZON.md](store/AMAZON.md)); if you try it, the
[real-device checklist](store/AMAZON.md#real-device-checklist) says what to
report on issue #91.

Fire OS is a fork of Android, and Homeframe for TV uses no Google service, so
the same app runs there, with limits Amazon sets:

| | On a Fire TV |
| --- | --- |
| Which ones | Fire OS 7 or later (Android 9 or later): **Fire TV Stick 3rd generation and Lite (2020), Fire TV Stick HD (2024), Fire TV Stick 4K Max (2021 and 2023), Fire TV Stick 4K 2nd generation (2023), Fire TV Stick 4K Plus (2025), Fire TV Cube 2nd and 3rd generation**, Amazon's Fire TV sets from 2020 on and other makers' Fire TV sets. Check **Settings → My Fire TV → About**. On Fire OS 7 (Android 9) the app was tried only on an Android 9 emulator. |
| Which not | Fire OS 6 and older (Android 7.1 or older): Fire TV Stick 4K 1st generation (2018), Fire TV Cube 1st generation, the sticks and sets before 2020. **Vega OS** sticks (Fire TV Stick 4K Select, Fire TV Stick HD 2026, Fire TV Stick 4K 3rd generation) run no Android apps at all and take apps only from Amazon's Appstore. |
| Home screen | Homeframe is an app you open from **Your Apps**. Fire TV always returns to Amazon's home screen; Homeframe cannot replace it. |
| The doorbell over what you are watching | Only after one ADB command (below): Fire TV's settings have no "Display over other apps" switch. Without it, the doorbell, cameras and messages show while Homeframe is open, and the admin's Device health page says so. |
| Updates | From the server, like any TV, when it was installed from here. Homeframe is not on Amazon's Appstore yet (a listing is prepared, not published). An install from there would be updated by the Appstore and could not show the doorbell over other apps, and the two cannot be mixed: Amazon signs its copy with its own key, so uninstall one before installing the other. |

**Installing it (sideload).** On the Fire TV: **Settings → My Fire TV →
Developer Options**, turn on **ADB Debugging** (if Developer Options is not
listed, open **About** and select the device's name seven times). Its address
is under **Settings → My Fire TV → About → Network**. Then either:

- **From the admin:** **Screens → Add a screen → Add a TV** with that address, as for
  any Android TV. The Fire TV asks "Allow USB debugging?": choose **Always
  allow from this computer**. The guide installs the app, grants what it can
  over ADB (including display over other apps) and pairs the TV. Its step
  that makes Homeframe the home screen has no effect on Fire OS.
- **By hand**, from a computer with `adb`:

  ```bash
  adb connect <fire-tv-address>:5555
  adb install homeframe-tv-<version>.apk   # the TV app's file from the release page
  adb shell appops set app.homeframe.tv SYSTEM_ALERT_WINDOW allow   # alerts over other apps
  ```

  Open Homeframe on the TV; it finds the server and shows a six-letter code
  for **Screens → Add a screen**.

## If it goes wrong

| The guide says | Do this |
| --- | --- |
| The TV app has not been uploaded | The server was built from source: upload the `.apk` ([Before you start](#before-you-start), step 2). |
| The TV is not letting this computer in | Go back to *Connect* and accept on the TV. |
| The TV did not accept that code | Pair again on the TV for a new code. |
| The TV stopped answering | Check it is on and on a network the server can reach (the same one, or another the router passes between); try again. |
| Updates fail with "Connection refused" (a Google TV) | Turn *Wireless debugging* back on in *Developer options*; Homeframe finds the new port within a few minutes. Still failing: **Connect again** on the TV's page. |
| Never checks in | Check port 8520 is open on the server and the address under **Settings → Network & sign-in → TVs** is one the TV can reach. |
