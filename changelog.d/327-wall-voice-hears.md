- **Wall voice keeps answering (#327):** a wall screen's voice assistant
  could stay deaf for hours while Home Assistant still showed it as fine.
  Two ways it happened, both fixed:
  - after Home Assistant dropped the connection, the assistant waited for
    a reconnect that never came. Now a screen restarts its voice assistant
    when it has been disconnected for 10 minutes (with a growing gap if it
    keeps happening);
  - a reSpeaker that dropped off USB and came back after the screen's agent
    had restarted was never set up again. The agent now checks that the
    voice microphone is joined to the device as it is now and sets it up
    again when it is not, and while the voice assistant listens it checks
    every few minutes that the microphone sends sound (one second, levels
    only). A microphone array with a known fault is restarted by the screen
    itself, and the voice assistant too if it still hears nothing.
  The screen's Device page and Device health say when the voice assistant
  can't hear or has lost Home Assistant, and how often the screen restarted
  it. Screen agent 0.7.30.
