# App access, permission and foreground-service declarations

Play Console → the app → **Policy and programs → App content**. The play builds
need only these; everything else that would need a form was left out of them
(POLICY.md).

## App access (both apps)

The same goes for the iOS and Apple TV apps' App Store review (App access:
no sign-in needed): their first screen has **Try a demo house** too, with the
same made-up house, so reviewers need no server.

Choose **All functionality is available without special access**. Both apps
have **Try a demo house** on their first screen (docs/DEMO.md, "In the apps"):
the whole app on a made-up house, with no Homeframe server, no account, no
password and no network. If the form still asks for instructions, paste:

```text
No account or server is needed. On the first screen ("How will you use this device?"
on a phone or tablet, "Set up Homeframe" on a TV), choose "Try a demo house" (on a TV
it has the highlight; press OK). The app then runs on a
built-in made-up house: a "Demo house" label is shown, every value is invented, and
nothing is sent over the network. "Leave demo" (TV: on the home screen and at the top
of Settings; tablet: on the label) goes back to the first screen.

In real use the app is the screen for the user's own self-hosted Homeframe server and
Home Assistant on their home network; pairing is by a code shown on the first screen.
```

What the reviewer sees there:

| App | In the demo house |
| --- | --- |
| TV | Home (clock, weather, today's calendar, who is home, the family note, the room's lights and thermostat, what's playing), New in Plex with a preview (made-up titles; Play says what would happen), the weather screen, the music screen and music mode, the morning brief, Settings |
| Tablet | The kitchen's wall board: clock, weather, calendar, the note, the lights, timers and the rest of the board; taps change the made-up house |

The demo asks for no permission: the tablet's access screen (camera,
microphone, notifications) comes only after pairing with a real server as a
screen for a room.

**As my personal app** (#90, docs/TABLET-APP.md "Phone mode") the app never asks
for the microphone, starts no foreground service and holds no kiosk: after
pairing it asks only for notifications (messages to the person), with a screen
saying what they are for first. The camera is asked for in two places. **Take a
photo** in Send a photo (#400, `SendPhotoActivity`, someone's own app) asks when
it is tapped, and the phone's own camera app takes the picture, which goes to
the person's server when they tap Send. No media permission is used: a photo is
chosen in Android's photo picker. The other, on either use, is the setup
screen's **Scan a code** button (#108, `ScanActivity`),
which reads the QR code on the Homeframe admin's Add a screen page. The camera
is asked for when that button is tapped, used only while the scanner is on
screen, the pictures are looked at on the device for the code and never kept
or sent, and a device that is set up never opens it. Its background work is a periodic
`JobScheduler` job (about every 15 minutes, network required), which needs no
declaration. Its quick-settings tile and home-screen widget need none either.
The camera, microphone and foreground-service declarations below are for the
room's-screen use only.

## Foreground service permissions

Asked for each FGS type in the manifest. One short video each (a phone or
screen recording uploaded unlisted to YouTube, or a Drive link): open the app,
show the feature, show the notification.

### Homeframe for TV

| Type | Paste as the description | Video shows |
| --- | --- | --- |
| `specialUse` ("Home screen live connection to the home hub and Home Assistant") | Homeframe for TV is the TV's home screen for a self-hosted smart-home server. A foreground service holds the live connection to the user's own Homeframe server and Home Assistant on their home network, so that the doorbell camera, alerts and the room's controls appear on the TV immediately, even while another app (for example a film) is playing. The user can see it in the "Homeframe connection" notification. No other API covers a persistent local-network connection that must react within a second. | A doorbell press (from the admin's test button) popping up over a video app; the notification. (A TV set up against a real server: the demo house has no doorbell.) |

### Homeframe for tablets

| Type | Paste as the description | Video shows |
| --- | --- | --- |
| `specialUse` ("Wall panel connection to the home's screens server") | The app turns a tablet into a wall panel for the user's own home server. A foreground service holds the live connection to that server on the home network, so the screen wakes, dims, shows alerts and rings alarms at once when the server says so, while the screen rests. No other API covers a persistent local-network connection that must react within a second. | The admin turning the panel's screen off and on, the alert arriving, the notification |
| `camera` | Optional, off until the user turns it on in the Homeframe admin and allows the camera. While the panel rests, the front camera looks for a face to wake the screen and counts whether the room is occupied, and (if the user turns on hand gestures) looks for a hand gesture, on the device; and, if the user turns on the camera stream, sends video to the user's own recorder while everyone is out. It must keep working with the screen off, which needs a foreground service. | Allowing the camera on the setup screen; walking up to the resting panel and it waking |
| `microphone` | Optional, off until the user turns on the voice assistant or the intercom and allows the microphone. The panel listens for a wake word on the device and then streams the request to the user's own Home Assistant, as a smart speaker does; intercom calls between the household's screens. It must listen with the screen off, which needs a foreground service. | Allowing the microphone; saying the wake word to the resting panel and Home Assistant answering |

## Bluetooth and location (tablet)

The optional Bluetooth proxy for Home Assistant (#241, off until the user turns
it on in the admin) scans for Bluetooth LE advertisements and passes them to the
user's own Home Assistant on the home network. Android 12 and later:
`BLUETOOTH_SCAN` declared `neverForLocation`, no location, and
`BLUETOOTH_CONNECT` for the proxy's optional active connections (also off until
turned on: Home Assistant then connects to the user's own devices through the
tablet). Android 9 to 11:
`ACCESS_FINE_LOCATION`, which those versions require for any Bluetooth scan
(`maxSdkVersion` 30, so it is not requested on 12 and later), and no
`ACCESS_BACKGROUND_LOCATION`: no location declaration form. The app never reads
a location; Data safety stays "location: not collected". The setup screen's
"Nearby Bluetooth devices" row is its prominent disclosure.

**Timers on someone's own phone (#400)** add nothing to declare: no foreground
service, and no new exact-alarm permission (`SCHEDULE_EXACT_ALARM` was there for
a room's alarms, and its person allows it). `POST_PROMOTED_NOTIFICATIONS`
(Android 16's Live Updates) is granted at install and has no form. On the App
Store they add `NSSupportsLiveActivities` to Info.plist, which is no entitlement
and asks for nothing in App Store Connect.

**Home or away (phones, #400)** needs no location permission as shipped: it goes
by the home network. What Google Play would ask for before the app could use the
phone's location instead (checked 2027-01):

- **While the app is open** (`ACCESS_FINE_LOCATION` on Android 12 and later): the
  precise location declaration in App content, which every app with that
  permission must complete: which features need it, and why approximate location
  or the one-time location button is not enough
  ([policy](https://support.google.com/googleplay/android-developer/answer/17033915)).
  Data safety then says location is used.
- **While it is closed** (`ACCESS_BACKGROUND_LOCATION`): the background location
  declaration as well, for one feature: why it needs the background, and a video
  of 30 seconds or less that shows the in-app disclosure, the permission being
  given and the feature working in the background. The disclosure is shown in
  normal use, says "location" and that it is used when the app is closed. The
  privacy policy must cover it, in the listing and in the app. Then a review
  ([requirements](https://support.google.com/googleplay/android-developer/answer/9799150)).

## Full-screen intent (tablet)

Play Console → **Full-screen intent permission**: the app's core use is
**"Alarm"** (the panel's alarms ring over the lock screen). Video: an alarm
set in the admin ringing on a locked tablet; Snooze; Dismiss.

## Not needed (left out of the play builds)

Accessibility API, `QUERY_ALL_PACKAGES`, `USE_EXACT_ALARM`,
`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`, `REQUEST_INSTALL_PACKAGES` (the
direct tablet build's self-update only, #111: the Play builds have neither the
permission nor the code, so no form), device admin.

## Prominent disclosure (tablet, in the app)

`AccessPanel` in `tv-app/tablet/src/main/java/app/homeframe/tablet/SetupViews.kt`,
shown right after pairing: one row per permission or special access, each
saying what it is for and where the data goes, with its own button
("Allow camera", "Allow microphone", …) before Android's own dialog. Nothing is
asked without that tap; everything is optional. That screen is what the
camera and microphone videos should open on.
