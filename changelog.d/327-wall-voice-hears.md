- **Wall voice keeps hearing after its microphone drops off USB (#327):** a
  reSpeaker that restarted itself after the screen's agent had restarted
  was never set up again, so the screen stayed online in Home Assistant
  and never woke to its wake word. The agent now checks that the voice
  microphone is joined to the device as it is now and sets it up again
  when it is not, and while the voice assistant listens it checks every
  few minutes that the microphone sends sound (one second, levels only).
  A microphone array with a known fault is restarted by the screen itself.
  When the voice assistant can't hear, the screen's Device page and Device
  health say so, and its history says when. Screen agent 0.7.30.
