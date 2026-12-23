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
| Live video over WebRTC, quicker to start | Cameras Home Assistant streams over WebRTC: any camera when Home Assistant's go2rtc is set up (it is by default since Home Assistant 2024.11), and cameras with WebRTC of their own, like Nest and Ring. |
| A new picture every second | Cameras Home Assistant can't stream at all, only show a picture of. |
| On a TV | The TV app's Cameras screen lists Home Assistant's cameras. The highlighted tile, a camera opened full screen and the doorbell window play live video for cameras Home Assistant can stream. The others show a new picture a few times a second. On an Apple TV the grid shows pictures, and a camera opened full screen plays live. In the TV's settings, **Only these** lists Home Assistant's cameras to pick from, and a camera added to Home Assistant shows up on TVs set to **All cameras**. |

Live video reaches the screens the way Frigate's does: the screen decodes it in hardware, and you choose how many cameras play at once as before. A screen tries WebRTC first. If it doesn't start within a few seconds, the screen plays the camera's HLS video, then refreshing pictures. With WebRTC, only the setup goes through the Homeframe server, and the video comes straight from Home Assistant (or, for Nest and Ring, from the camera's service). The screen needs to reach Home Assistant's go2rtc on your network. HLS video runs through the Homeframe server. On a TV, the server passes on Home Assistant's own low-latency video (HLS), so the TV never gets Home Assistant's address either. Expect a second or two of delay.

These brands were looked at: Reolink, UniFi Protect, Ring, Nest, Eufy, Tapo, Amcrest, Hikvision and Dahua (through ONVIF or RTSP), and Home Assistant's generic camera. Any camera Home Assistant has works the same way: only what Home Assistant can do for it differs.

## How Homeframe finds it

Homeframe reads Home Assistant's cameras with the connection it already has, and picks them by name: you never type a camera's ID. The server asks Home Assistant for each picture and passes it on. Your screens never get Home Assistant's address or its sign-in.

## Not yet

- **Events and faces**: the event strip under a camera, "who's at the door" and greetings by name need [Frigate](frigate.md).
- **Talking back** works on cameras Home Assistant says take sound (two-way audio over WebRTC, for example Reolink and Ring). Two-way audio is a Labs feature in Home Assistant: turn it on under Settings → System → Labs. The **Talk** button shows on the camera's sheet and the doorbell card on screens that are allowed to call (the same rule as the intercom).

## Common problems

- **"Camera not found"**: the camera was removed or renamed in Home Assistant. Pick it again in the board or doorbell settings.
- **"Home Assistant unreachable"**: the Homeframe server cannot reach Home Assistant right now. It tries again on its own.
- **A picture every second instead of video**: Home Assistant can't stream that camera here. In Home Assistant, check the camera's live view.
- **WebRTC never starts, then HLS plays**: the screen couldn't reach Home Assistant's go2rtc directly (another network or VLAN, a firewall on its WebRTC port, 8555 by default). Video still plays, a few seconds later.
- **No Talk button**: Home Assistant doesn't say this camera takes sound, two-way audio is off in Home Assistant's Labs, or this screen isn't allowed to call.
- **Video stops after a few seconds**: Home Assistant's stream ended. Check Home Assistant's log for "stream" errors from that camera.
