# Hand gestures

Hold a hand up to an Android tablet's front camera to control music, or to start anything you like in Home Assistant: an open palm pauses or plays, thumbs up or a swipe goes to the next track.

## Do you need it?

No. It is off until you turn it on, one tablet at a time. Useful in a kitchen, where your hands are messy, or anywhere you would rather not walk up and touch the screen.

## Privacy

The tablet looks at its camera's pictures itself and never sends them anywhere: not to the Homeframe server, not to Home Assistant, not to the internet. The model that recognizes hands is part of the app. Only the gesture's name (for example "open palm") leaves the tablet.

## Turning it on

1. Open the tablet's page under **Screens**, find **Hand gestures**, and turn on **Use hand gestures**. The tablet needs the camera allowed (the setup steps ask for it).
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

The tablet looks a few times a second, and only while its screen is awake and Homeframe is in front: an asleep screen does not look. On battery it looks half as often, and not at all below 30%.

This is new and **not yet seen on a real tablet**. If it reacts to things it should not, or misses your hand, turn it off and tell us on GitHub which tablet it is.

## Common problems

- **Nothing happens**: check the tablet's page says a gesture was seen. If it does, check the media player picked; if it does not, the camera may not be allowed, or the security camera stream may be using the camera (gestures do not look while it streams).
- **It reacts to people walking past**: a pose has to be held still, so passing hands should not count. Tell us if they do.
