- **Console time with real consoles (#367):** a console's activity sensor
  (the PS5 MQTT bridge's "PlayStation activity": "idle", "playing", "none"
  in rest mode) can now say when it's in use. Home Assistant losing a
  console's integration for a few minutes no longer stops the count, the
  pick on the chart or game mode; after five minutes with no news it counts
  as off from when the news stopped. The "time almost up" heads-up is no
  longer held back by game mode on the TV it's meant for.
