# Cameras from Home Assistant

No Frigate? Homeframe shows the cameras Home Assistant already has: a Reolink, UniFi Protect, Ring, Nest, ONVIF or plain RTSP camera added there is a camera on your screens.

## What it adds

- Camera tiles on wall screens and tablets, and the cameras on a board's Cameras page.
- The doorbell: its camera on every screen that rings, and in the TV's doorbell window.
- Camera popups from rules, with the camera's picture.

## Do you need it?

Nothing to install. With no Frigate connection, Homeframe offers Home Assistant's cameras wherever you pick a camera. With Frigate, Frigate's cameras are used as before, and a doorbell whose camera Frigate does not have gets Home Assistant's.

## What "works" means

| What you see | When |
| --- | --- |
| A still picture at once | Every camera Home Assistant shows a picture for. |
| Live video a few seconds later (Home Assistant starts the stream when asked) | Cameras Home Assistant can stream (it says so with the camera's "stream" feature): most Reolink, UniFi Protect, ONVIF and RTSP cameras, and older Nest cameras. |
| A new picture every second | Cameras Home Assistant cannot stream to Homeframe: Ring, newer Nest cameras that only offer WebRTC, and cameras that only have a picture. |
| On a TV | The TV app's Cameras screen lists Home Assistant's cameras. The highlighted tile, a camera opened full screen and the doorbell window play live video for cameras Home Assistant can stream. The others show a new picture a few times a second. On an Apple TV the grid shows pictures, and a camera opened full screen plays live. In the TV's settings, **Only these** lists Home Assistant's cameras to pick from, and a camera added to Home Assistant shows up on TVs set to **All cameras**. |

Live video reaches the screens the way Frigate's does: the screen decodes it in hardware, and you choose how many cameras play at once as before. Each camera stream that is playing runs through the Homeframe server. On a TV, the server passes on Home Assistant's own low-latency video (HLS), so the TV never gets Home Assistant's address either. Expect a second or two of delay.

These brands were looked at: Reolink, UniFi Protect, Ring, Nest, Eufy, Tapo, Amcrest, Hikvision and Dahua (through ONVIF or RTSP), and Home Assistant's generic camera. Any camera Home Assistant has works the same way: only what Home Assistant can do for it differs.

## How Homeframe finds it

Homeframe reads Home Assistant's cameras with the connection it already has, and picks them by name: you never type a camera's ID. The server asks Home Assistant for each picture and passes it on. Your screens never get Home Assistant's address or its sign-in.

## Not yet

- **Events and faces**: the event strip under a camera, "who's at the door" and greetings by name need [Frigate](frigate.md).
- **Talking back** through the camera needs Frigate's [go2rtc](go2rtc.md) for now.
- **WebRTC from Home Assistant**: cameras that Home Assistant only streams over WebRTC show a new picture every second instead.

## Common problems

- **"Camera not found"**: the camera was removed or renamed in Home Assistant. Pick it again in the board or doorbell settings.
- **"Home Assistant unreachable"**: the Homeframe server cannot reach Home Assistant right now. It tries again on its own.
- **A picture every second instead of video**: Home Assistant cannot stream that camera here. In Home Assistant, check the camera's live view. If that is WebRTC only, this is expected.
- **Video stops after a few seconds**: Home Assistant's stream ended. Check Home Assistant's log for "stream" errors from that camera.
