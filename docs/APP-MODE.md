# App mode: your phone as an app

When someone sets up the Homeframe iPhone or Android app as a **Personal app**,
their phone opens as an app, not as a board: tabs along the bottom, a large
title that shrinks into the bar as you scroll, rows with switches, bottom
sheets with big sliders, and a mini player on every tab. A **Screen for a
room** (a wall tablet, an old phone on a stand) stays a display and never
becomes an app.

## What decides it

The phone face asks the server for the person's layout
(`GET /api/app/layout`) while its code loads. The server answers for a
personal app (the panel's owner) or a signed-in person, and says 404 for a
room's screen. With no answer the phone page (`window-phone.js`) is drawn, as
before. Previews can pin it: `?app=1&layout=kid` draws a starting layout,
`?app=0` the phone page.

## The layout

Each person has one small layout, kept on the server (`app_layouts`, keyed by
person):

```json
{
  "version": 1,
  "tabs": [
    { "id": "home", "kind": "home", "title": "", "sections": ["status", "favorites", "climate", "quick"] },
    { "id": "music", "kind": "music", "title": "", "sections": ["nowplaying", "speakers", "queue", "browse"] }
  ],
  "favorites": ["light.kitchen", "scene.movie_night"],
  "first": { "home": "home", "away": "cameras" }
}
```

- Up to **5 tabs**. Kinds: home, rooms, music, cameras, security, inbox, and
  custom (a tab with its own name).
- Up to 12 **sections** on a tab: status, favorites, rooms, lights, climate,
  security, cameras, nowplaying, speakers, queue, browse, quick, today,
  chores, inbox, message and car.
- Up to 24 **favorites**, pinned at the top of the Favorites section. A lock or
  an alarm panel is never a favorite: those go through Doors and alarm and
  their PIN.
- `first` is the tab the app opens on at home and while away
  ([Home and away](#home-and-away)).

The layout says what the app shows and where. It grants nothing: every control
on it goes through the same checks as anywhere else (docs/PERMISSIONS.md). A
kid's layout drops security, cameras, climate and the car, and a kid may pin
only lights, switches, fans, blinds, speakers and scenes.

People change theirs in the app with **Edit**: add, remove and drag tabs and
sections, pin favorites, choose what opens first at home and away, or **Start
over** from a starting layout. Admins see each person's layout under
Design → Templates → Phone app layouts, and can reset one.

## Starting layouts

| Layout | Tabs |
| --- | --- |
| Home | Home (status, favorites, heating and cooling, quick) · Rooms · Music · Cameras · Inbox (today, messages) |
| Away | Home (status, doors and alarm, lights, heating and cooling, car) · Cameras · Rooms · Music |
| Quick | Home (status, favorites) · Rooms · Music |
| Cameras | Cameras (opens first) · Home (status, doors and alarm) · Rooms |
| Kid | Home (chores, favorites, reach someone) · Rooms · Music |

## How it behaves

- **Tabs** stay put at the bottom; tapping the tab you are on goes back to its
  top screen. Each tab keeps its own stack of screens.
- **Drill down**: Rooms → a room (lights with switches, scenes, blinds,
  speakers, fans) → a device. Swipe sideways in a room for the next one.
  Cameras → a camera, live.
- **Music**: now playing with big art and controls, rooms and speakers to
  group and ungroup, up next, and find music. The mini player above the tab
  bar opens now playing.
- **Sheets** come up from the bottom with a Done button, and close with a
  pull down, Back or Escape.
- **Toggles** change at once and settle when the house answers.
- **On its side** the app uses two columns and puts cameras side by side.
- **Pull to refresh** where the page is an app (inside the Homeframe app or
  added to the home screen).
- Controls are at least 44 points, typed fields at least 16 px (no zoom), and
  Reduce Motion turns the slides into fades.

## The app bridge (version 2)

The page talks to the app around it through `window.HomeframeApp`
(`frontend/src/core/native.js`). It sends one JSON message per request,
`{v: 2, id, cmd, args}`, and the app answers `{id, ok, result | error}`
(`window.__homeframeNative(...)` on iPhone, `HomeframeApp.onmessage` on
Android). The page asks only for what the app said it can do: the iPhone app
lists its capabilities on the object, the Android app answers `hello`. In a
plain browser there is no object and the page does without (sharing falls
back to the browser's own share).

| Command | iPhone | Android | What it does |
| --- | --- | --- | --- |
| `hello` | yes | yes | version, mode and capabilities |
| `haptic` | yes | yes | a tap under the finger on a switch or a scene |
| `share` | yes | yes | the system share sheet |
| `photo` | yes | yes | the photo picker, handed to the page |
| `biometric` | yes | yes, where the device has a strong fingerprint or face reader | the person's own PIN, kept behind Face ID, Touch ID or Android's fingerprint or face: `{action: "status" \| "unlock" \| "offer" \| "forget"}` |
| `quickButton` | yes | yes | hide or show the app's floating + (quick add): `{state: "hidden" \| "shown"}` |
| `quickAdd` | yes | yes | open the app's quick add sheet |
| `sendPhoto` | yes | yes | open the app's Send a photo sheet (the camera, the photo picker, the screens) |
| `timers` | yes | yes | a timer of the house started, changed or went: the app reads them again, so the phone's own countdowns follow ([Timers](#timers)) |

### The quick add corner

The apps float a + (quick add) in the board's bottom trailing corner, 56
points across and 16 from the edges. In app mode that corner holds the last
tab and the end of the mini player, so the page decides who has it as soon as
the app has said what it can do (`cornerOwner` in `core/native.js`):

- **An app with `quickButton` and `quickAdd`:** the page sends
  `quickButton {state: "hidden"}` and shows its own + in the top bar, which
  sends `quickAdd`. Leaving app mode (the phone page, another board) sends
  `quickButton {state: "shown"}`. The app also shows the + again at each new
  page, so a page that never asks (an older server) keeps it.
- **An older app, without them (a version 1 app included):** the + stays, and
  the page keeps out from under it (`leaves-corner`): the tab bar and the mini
  player end 72 px short of the trailing edge, and a screen with no tabs ends
  above it.
- **No app (a browser, an added-to-home-screen page):** there is no +, and
  nothing changes.

`window-app-corner.test.js` checks all three, and that the corner the page
leaves is still as large as the + both apps draw.

Only the server's own page, in the main frame, in a Personal app, is listened
to; anything else is ignored, as the older `openSettings` message was.

**A face or finger never replaces the PIN check.** The app keeps the person's own
PIN locked behind it and hands it to the page to send; the
server checks it exactly as if it were typed, with the same lockout. Nothing in
the app or the page says "it was them" to anybody.

- **Kept only when** they typed it, the server took it, and the server said it
  is this app's person's own: the result then carries `own_pin`, a mark of
  their PIN as it is now (`panels/personal.py`). Another adult's PIN typed on
  this phone gets no mark. Then the app itself asks, once.
- **Where, on the iPhone:** `kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly` with
  `.biometryCurrentSet` (`Personal/PinVault.swift`): in no backup, on no other
  device, and gone when a face or finger is added or removed.
- **Where, on Android:** sealed (AES-GCM) by a key made in Android's keystore
  (`PinVault.kt`) that needs a strong (Class 3) fingerprint or face for every
  single use, through the prompt's `CryptoObject`, and that Android throws away
  when a fingerprint or face is added. Never a weaker face unlock, never the
  device's own PIN or pattern. The sealed PIN is in the app's no-backup folder.
  A device without a strong reader does not name `biometric` in its `hello`, so
  the page never offers it.
- **Let go of when** the mark in `GET /api/agent/personal` changes or goes (the
  PIN was changed or removed, or they are no adult of the house any more), the
  server says the PIN is wrong, the app is unpaired or becomes a room's
  screen, or they turn it off in the app's settings. Until the app has heard of
  a change, the old PIN is refused like any wrong one.

## Home and away

Who decides whether the app opens on the home tab or the away tab:

1. **Home Assistant, when it knows.** If the person's `person.*` says home or
   away (a zone such as School is away), that is the answer, and the phone is
   not asked. Home Assistant's own app already reports them, so a second
   reporter would only disagree with it: the server refuses it (409), and
   deletes what a phone said before.
2. **The person's own phone, if they turned it on** (app settings → **Home or
   away**). This is for a house without Home Assistant, or a person it has no
   tracker for.
3. **Otherwise nobody.** The app opens as the board's own context says (an
   away board opens as away), and as before for everyone else.

**What the server holds** (`backend/homeframe/panels/phone_where.py`): for each
person who turned it on, which phone, and the word `home` or `away`. No
coordinates (the route refuses any other field), no time, no history; the
activity log says that it was turned on or off, never where anybody is. It is in
no backup. It is deleted when they turn it off, unpair, remove the account, or
the phone becomes a room's screen or somebody else's. One phone per person: turn
it on at a second one, and the first is told to stop.

**Only from that phone.** `GET` and `POST /api/agent/personal/where` take the
app's own key and nothing else: not an admin's session, not another person's
phone. So nobody can turn it on for somebody else.

**What it is used for:** the tab the app opens on, and who is home in the
household widget and the app's status line, by name. A parent sees a kid's home
or away like anyone's, and nothing more. A Guest is not told. **What it is never
used for:** it is no Home Assistant entity; no rule, alert, board choice,
permission or PIN check reads it. A phone that says "home" unlocks, opens and
disarms nothing, and every PIN is asked for as before
(`tests/integration/test_phone_where.py`).

**When a phone goes quiet** its word stops counting: 12 hours after it was last
heard from, or two hours in a house with no address away from home, where the
phone could not have said that it left.

**Nobody's home is never a guess.** While somebody of the house is not known to
be home or away, the answers say `unsure`, and the app and the widget name who is
out instead.

### How the phone knows

**The home network first, on both platforms, with no permission.** The app
checks in with the server anyway. If the server's home address answered over
Wi-Fi, and that address is one on a home network, they are home. If the house
answered only at its public address, they are away: at once on mobile data, and
on other Wi-Fi the second time in a row. With a VPN on, or with no answer at
all, it can't tell and says nothing. Its weak spot is mobile data at home, which
looks like away.

**The iPhone's location, as two more steps**, each with its own button and
iOS's own question:

- **While Using the App:** "I'm at home now" remembers the place in the
  phone's keychain, on this device only. Each time the app opens it asks iOS for
  one fix, good to 100 meters. Within 150 meters is home, clearly more than 200
  is away, anything between or too rough decides nothing.
- **Always:** iOS watches one circle of 200 meters around home and starts the
  app when they cross it. Everything above keeps working if they say no.

**Android has the home-network version only.** Google Play asks for a
declaration and a review for precise location, and a second one with a video
for location in the background, and approximate location (about two kilometers)
can't tell home from the next street. The app asks for no location on Android 12
and later.

### Background refresh and the battery

Nothing wakes the phone more often than before. The home-network check rides on
the check the apps already make for messages and widgets: on Android every 15
minutes, on the iPhone when iOS grants a background refresh (asked for no
sooner than 15 minutes, and iOS decides). When the word changes, the household
widget is drawn again.

What the platforms say about the cost, with no figure from either:

- Apple: `requestLocation` stops location services once it has its fix, "letting
  location hardware power down if not being used elsewhere", and region
  monitoring "should always be considered before significant-change location
  updates"
  ([Energy Efficiency Guide](https://developer.apple.com/library/archive/documentation/Performance/Conceptual/EnergyGuide-iOS/LocationBestPractices.html)).
  The system itself watches the circle, also while the app is not running
  ([Region Monitoring](https://developer.apple.com/library/archive/documentation/UserExperience/Conceptual/LocationAwarenessPG/RegionMonitoring/RegionMonitoring.html)).
- The cost has not been measured on a real phone.

### The page

The layout answer (`GET /api/app/layout`, and the layout handed over at boot)
carries `where` and `house`. The apps also tell the board's page directly:
`window.__homeframeWhere` and a `homeframe:where` event
(`frontend/src/core/native.js` `appWhere`), so the right tab shows without
another request. The page moves to it only while the person has not gone anywhere
themselves since the app came to the front.

## Timers

A timer running at home shows on the phone (#400): in the app, and outside it
as a Live Activity (iPhone) or a notification (Android). The server has the one
list, `panels/timers.py`; nothing on the phone counts for itself.

### Which timers

- **The kitchen's** (`cook/service.py`): a recipe's, one started under
  **Timers** on any screen or in the app, and one an AI assistant or an
  automation started.
- **Home Assistant's** `timer.*` that a board shows on a Timer tile, for who may
  see that board. They can be paused and stopped where the person's profile
  allows it. Home Assistant has no way to make one longer than it was set for,
  so they have no **+1 min**.
- **Not** a timer set by voice through Home Assistant's own assistant: it lives
  on the speaker or tablet that heard it, and Home Assistant tells nobody else.

The rules are the walls': any screen sees and stops the kitchen's timers, a
child's and a guest's too. A guest whose stay is over sees none.

### In the app

While one runs, the home tab starts with **Timers** and a row for each; a tap
opens the Timers sheet, which the **⋮** menu has always had: start one, add a
minute, pause, stop. The list comes with the layout and follows the `cook`
push; Home Assistant's are read when the sheet opens.

### Outside the app

**App settings → Timers**, kept on the phone: **Off**, **Those I start here**
(how it starts) or all the house's. The system's question about notifications
comes when somebody starts a timer in the app, or chooses to see them.

| | iPhone | Android |
| --- | --- | --- |
| While it runs | A Live Activity on the lock screen and in the Dynamic Island, iOS 16.2 and later, for timers of up to 8 hours and at most four at once | A quiet notification that counts down. On Android 16 one started here asks to be a [Live Update](https://developer.android.com/develop/ui/views/notifications/live-update) |
| Buttons | +1 min, pause, stop: iOS 17 and later, on an unlocked phone. Before that a tap opens the app | +1 min, pause, stop |
| At the end | A notification iOS keeps, so it comes on time with the app closed | An alarm of the app's, which asks the house first |
| When it starts | Only while the app is open | At any check |

[ActivityKit](https://developer.apple.com/documentation/activitykit/displaying-live-data-with-live-activities)
lets an app start a Live Activity only while it is in front; a button of the
activity's own (a `LiveActivityIntent`) runs in the app's process without
opening it. iOS ends one after 8 hours and keeps it on the lock screen for up to
4 more. Nothing ends it at zero: it goes stale, and iOS draws it once more when
it likes. One that was swiped away is not started again.

### What a closed app can't know

There is no push service, so a timer started, changed or stopped somewhere else
in the house reaches a closed app only at its next check: about every 15 minutes
on Android, when iOS allows it on an iPhone. What that means for a timer
stopped at home:

- **Android** asks the house at the end, for up to 4 seconds. Stopped: no sound,
  the countdown goes. Changed: it waits for the new end. No answer: it rings.
- **iPhone** can run nothing when a notification comes, so it rings.
- It rings **once**, with the one short notification sound, and the words under
  it say "Unless someone stopped or changed it at home." They are left out only
  where the house itself said the timer went off.
- The next time the app opens or checks, the countdown and the notification of a
  timer that is gone go too.

### On time, on Android

An alarm is exact only where Android lets the app set exact ones
([alarms](https://developer.android.com/develop/background-work/services/alarms)).
The app from your own server may. The Google Play build asks for
`SCHEDULE_EXACT_ALARM`, as it already did for a room's alarms, and its person
allows it under **Alarms & reminders**; until then Android may be up to an hour
late, later still in Doze, and the app's settings say so with a button to it.
`USE_EXACT_ALARM` needs no such step, but Google Play allows it only for alarm,
timer and calendar apps, with a declaration to fill in, and could take the whole
app down for it. The Play build leaves it out.

## Next: what only the apps can do

Planned, in order:

1. **Actionable notifications**: "Garage left open: Close" from the lock
   screen, through the same checks as the app.
2. **More Live Activities**: the washer, or now playing. The doorbell's needs a
   push to arrive in time. ([Timers](#timers) are done.)
3. **Lock screen and Control Center controls, and widgets**: a favorite as a
   control; "Add as widget" from a row.
4. **App Intents, Siri and Shortcuts**: "Movie night" or "Lock up" by voice
   or in a Shortcut.

Each needs a build and signing on a Mac (iPhone) or a release build (Android).
