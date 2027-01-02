# iPhone and iPad

The iPhone, iPad and Apple TV apps are in a closed TestFlight beta; App Store
review is pending. There is no public link yet: ask in the project's GitHub
issue for an invite (see [IPAD-APP.md](../IPAD-APP.md) and
[APPLE-TV.md](../APPLE-TV.md)). Before the app, and for devices it does not
cover, there are two ways to cover Apple devices:

## A. The web app, added to the Home Screen

Open the panel in Safari, **Share → Add to Home Screen**. It runs full screen
as a web app; Homeframe's panel is already a web page, and pairing by code
(`/pair`) needs no typing on the iPad.

- **Kiosk:** iPadOS *Guided Access* (Settings → Accessibility) locks the iPad to
  it, with a passcode to leave; *Auto-Lock: Never* keeps it awake.
- **Works:** the whole panel, touch, themes, the screensaver, alerts while it
  is open, the Screen Wake Lock API.
- **Doesn't:** anything in the background (iOS suspends web apps), waking the
  screen from the server, face wake and occupancy (no camera in the background),
  the voice satellite, alarms that ring with the app closed, battery care.
- **Cost:** nothing; no review, no account fees, no build.

## B. A thin iPad kiosk app (the native app, history)

A SwiftUI shell around `WKWebView` on `/panel`, with the native parts the
web cannot do: pairing by code, local-network permission, screen brightness,
idle timer off, and later face wake (Vision) and an alarm (local
notifications).

- **Review risk:** App Store guideline 4.2 (minimum functionality) rejects
  apps that are only a website; the native parts above are what get it
  through. Reviewers need a demo (the same "Try a demo house" the Android
  apps need).
- **Real kiosk** (Single App Mode, no Home button) needs the iPad
  **supervised** through Apple Configurator or an MDM: fine for enthusiasts,
  not for the non-technical install base.
- **Cost:** a Swift codebase to keep, an Apple review on every update,
  TestFlight for betas; about two to three weeks for a first version.

## Status

B is built: the native app is in TestFlight beta (App Store review pending),
and its demo house is what App Review uses. The web app (A) stays the way to
use an Apple device that cannot run the app, or to try Homeframe without
installing anything. For a wall panel that wakes itself, an Android tablet or
a Pi is still the better fit.

## Location (home or away, #400)

The app asks for location only after its person presses a button for it in its
settings: **While Using** first, **Always** as a separate, later choice, for one
circle around home. There is no `location` background mode. For App Review's
notes: App settings → Home or away → turn it on → "I'm at home now: remember
this place" → "Also while the app is closed". It works without either
permission, from the home network.

App privacy answers: the location stays on the device, so it is not
"collected". The word "home" or "away" goes to the user's own server only, never
to the developer.
