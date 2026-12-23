# Hand gestures

Hold a hand up to an Android tablet's front camera, or to the camera of a wall screen (a Raspberry Pi or a mini PC with a USB camera), to control music, or to start anything you like in Home Assistant: an open palm pauses or plays, thumbs up or a swipe goes to the next track.

## Do you need it?

No. It is off until you turn it on, one screen at a time. Useful in a kitchen, where your hands are messy, or anywhere you would rather not walk up and touch the screen.

## Privacy

The tablet looks at its camera's pictures itself and never sends them anywhere: not to the Homeframe server, not to Home Assistant, not to the internet. The model that recognizes hands is part of the app. Only the gesture's name (for example "open palm") leaves the tablet.

On a wall screen, the screen's own browser does the looking, the same way: small pictures, a few times a second, looked at and dropped in the browser. The recognizer (Google's MediaPipe, open source) and its model come from your Homeframe server, never from the internet, and are only fetched once you turn gestures on for that screen. The screen keeps them (about 22 MB) and fetches them again only when an update brings a new recognizer.

## Turning it on

1. Open the screen's page under **Screens**, find **Hand gestures**, and turn on **Use hand gestures**. A tablet needs the camera allowed (the setup steps ask for it). A wall screen shows **Hand gestures** once its camera is plugged in and seen (the same camera as **Take one picture** on its Device page).
2. Pick the **media player** the gestures control: the speaker in that room, or the tablet itself if it is a speaker.
3. Choose what each gesture does: pause or play, next or previous track, volume up or down, or nothing.

The gestures it knows: open palm, closed fist, pointing up, thumbs up, thumbs down, victory (two fingers), "I love you" (the sign), and a swipe to your left or right with an open hand. Hold a pose still for about half a second; the same gesture works again once you lower your hand.

## In Home Assistant

Every gesture, whatever it is set to do, also reaches Home Assistant as a `homeframe_gesture` event. Its data has `panel` (the screen), `panel_name`, `gesture` (`open_palm`, `closed_fist`, `pointing_up`, `thumb_up`, `thumb_down`, `victory`, `i_love_you`, `swipe_left`, `swipe_right`), `action` (what it did) and `media_player`. For example, a fist in the kitchen turns the lights off:

```yaml
triggers:
  - trigger: event
    event_type: homeframe_gesture
    event_data:
      panel: kitchen
      gesture: closed_fist
actions:
  - action: light.turn_off
    target:
      area_id: kitchen
```

## Battery and the screen

### On a tablet

The tablet looks a few times a second, and only while its screen is awake and Homeframe is in front: an asleep screen does not look. On battery it looks half as often, and not at all below 30%.

This is new and **not yet seen on a real tablet**. If it reacts to things it should not, or misses your hand, turn it off and tell us on GitHub which tablet it is.

### On a wall screen

The screen looks four times a second, only while it is lit: the black and night faces, and a screen that is off, do not look. A camera can be used by one thing at a time, so gestures give it up whenever something else needs it and take it back after:

- a call that shows this screen's camera, the **Take one picture** test, and the camera as a **house camera** (streaming to Frigate) all come first. With the house camera set to **Always**, gestures never get the camera; with **Only when nobody is home**, they get it whenever someone is;
- **Who's looking** with this screen's own camera waits while gestures look (its state says so). Use a Frigate camera for Who's looking if you want both.

Each look is timed. If looking takes more than about a third of one processor core, the screen looks half as often (twice a second); if even then it takes more than half a core, it turns gestures off by itself, and the screen's page in the admin says so and how long a look took. On an older x86 server core a look took about 80 ms with nobody in view; a Raspberry Pi 5 or a mini PC should manage, a Pi 4 likely at the slower rate, and an older Pi probably not. Turn gestures on again to try once more.

This is new and **not yet seen on a real Pi**. Tell us on GitHub how it does on yours.

## Common problems

- **Nothing happens**: check the screen's page says a gesture was seen. If it does, check the media player picked; if it does not, the camera may not be allowed, or the security camera stream may be using the camera (gestures do not look while it streams).
- **It turned itself off** (a wall screen): looking was too much for its processor. See above.
- **It reacts to people walking past**: a pose has to be held still, so passing hands should not count. Tell us if they do.
