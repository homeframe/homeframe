- **Change a small ESP32 touchscreen without installing it again (#398):** a
  screen now takes its room, its lights, scenes, thermostat and speaker, their
  names and order, its language and clock, the theme's colors and its
  brightness from Homeframe within a minute, while it runs. Its **Settings**
  (Screens → Small touchscreens) gain the brightness by day, left alone and at
  night, and how soon it rests. Only what is part of the firmware still needs
  an install (how it is mounted, a new key, server address or time zone, and
  Chinese, Japanese or Korean characters it has not got), and the screen's row
  says when and why. Its buttons now go through Homeframe, which checks each
  press against the room's controls, and straight to Home Assistant when
  Homeframe is not running. Screens with an older config keep working as they
  did and say so on their row: install the config once more to get this. Checked
  by compiling for every board and drawing it on a computer; not yet on a real
  board.
