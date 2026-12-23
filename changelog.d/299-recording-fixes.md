- **Fixes from the store videos (#299):** a doorbell test with the TVs turned on
  reaches the TVs again, and counts them; event times on boards follow the
  house's time zone, not the device's; on a TV, "Type an address" connects from
  the remote's OK and from a touch, and right at the end of the address moves to
  Connect; every Play build carries the demo house (or refuses to build without
  it, `HF_DEMO_OPTIONAL=YES` overrides); a rest timer under 30 seconds counts as
  30, and the admin says so; a tablet's voice satellite says in the admin when
  Home Assistant has no ESPHome connection to it, so it is not listening.
