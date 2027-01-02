# Photos on a Samsung Frame TV

A Samsung **The Frame** shows a picture while nobody is watching: its **Art
Mode**. Homeframe can make that picture one of your own photos, a new one each
day or every few hours, from the albums you choose. Nothing is plugged into the
TV and no Samsung account is used: Homeframe talks to the TV on your home
network.

> **Beta, and not yet tried on a real TV.** Nobody working on Homeframe has a
> Frame. This is built and tested against a pretend one that follows what
> open-source projects have recorded from real TVs. Samsung does not document
> how it works, so a TV update can change it. If you try it, tell us the model
> and how it went in an issue on GitHub.

## Which TVs

| The Frame | What to expect |
|---|---|
| 2017, 2018 | Not supported: their Art Mode speaks an older language. Homeframe says so when you connect one. |
| 2019, 2020 | May work. We found nobody's record of these years. |
| 2021 to 2024 | The ones it is made for. |
| 2025 and later | Left alone unless you choose otherwise: [see below](#2025-and-later-models). |

Other Samsung TVs with an Art Mode may work; Homeframe checks when you connect
one. What we know about each year, and where from, is in
[Photos on Samsung and LG TVs](../ART-TVS.md).

## Connect the TV

1. Turn the TV on, and find its IP address in the TV's own network settings. Give
   the TV a fixed address in your router, so it keeps it.
2. In the admin, open **Design → Pictures** and go to **Samsung Frame TVs** at
   the end of the page. Type the address and press **Connect the TV**.
3. The TV asks whether to allow **Homeframe**. Choose **Allow** with its
   remote.
4. Choose which photos it shows and how often they change, check **Show photos
   on this TV**, and press **Save**.

The next time the TV is in Art Mode, within about ten minutes, the photo
changes. **Change now** does it at once, and says why if it cannot.

### Which photos

- **The ones your screens rest on**: the house's screensaver photos.
- **Albums for this TV**: albums of its own, with the same
  [photo rules](frames.md#photo-rules) a Frame screen has.
- **The same as a room**: that room's photos and rules, whatever they become.

**Leave these people out** keeps photos with those people off this TV, whichever
you choose. Wide photos are preferred when there are any. A tall one is shown
whole, over a blurred copy of itself. Video clips are left out. The copy sent to
the TV carries no location or other details from the original.

## What Homeframe does, and never does

- It changes the picture **only while the TV says it is in Art Mode**. It never
  turns the TV on, never brings Art Mode up, never presses a key, and never
  changes the input or the TV's settings. If you are watching something, the
  photo waits.
- **What is already on the TV stays.** Homeframe deletes only photos it added
  itself, and keeps one of its own on the TV at a time.
- If the TV runs **its own slideshow** in Art Mode, Homeframe leaves it alone and
  says so. Turn the slideshow off on the TV to show these photos.
- If the TV **leaves Art Mode** right after a photo is sent, Homeframe stops and
  does not try again until you press **Change now**. A few people have seen this
  with other programs.
- A TV turned **upright** is left alone.

**Remove** takes Homeframe's photos off the TV and brings back the picture it had
before, if the TV is in Art Mode at that moment. If it is not, the admin says how
many photos may be left: delete them on the TV.

## 2025 and later models

These TVs say they are on standby both when they are off and when they are in
Art Mode, so Homeframe cannot tell which. It leaves them alone. In the TV's
settings there is **Change the picture even when the TV says it is on standby**.
Turn it on only when you are home to check, with the TV off, that **Change now**
does not light it up.

## If it does not work

- **Nothing answered at that address.** The TV has to be on. Samsung TVs accept
  these connections only from their own network: a TV on a guest network or a
  separate network for devices does not answer a Homeframe on another one.
- **The TV never asks, or asks every time.** In the TV's settings, look for the
  device connection manager. **Access notification** should be **First time
  only**, and Homeframe should not be denied in the device list.
- **The TV no longer lets Homeframe in.** Some TVs forget after a long time
  without power. Press **Connect again** and choose **Allow**.

## LG TVs

There is no way to do this on an LG TV that LG documents or that is widely
proven: LG offers no way for other software to put photos on the screensaver,
the Gallery Mode or Gallery+ of its TVs over your home network. What you can do:

- **LG's own way**: your photos in LG Gallery+ or the LG ThinQ app, with an LG
  account.
- **The TV's own browser**: open `http://<your-server>:8080/pair` in it and make
  it [a Frame](frames.md). It shows photos while that page is open, like any
  other app on the TV. It does not start by itself and is not a picture on a TV
  that is off. We have not tried it on an LG TV.
- **A small player on an HDMI input**: [a Raspberry Pi](raspberry-pi.md) as a
  Frame, or [an Android TV box](android-tv.md) with Homeframe, whose photos come
  up as its screensaver. This works on any TV.
