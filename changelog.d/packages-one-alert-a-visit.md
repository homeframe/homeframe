- **Packages: one alert a visit (#372):** a porch with two cameras and Frigate
  zones on it no longer sends a second "A package is at the door" (and a
  second phone push) when another camera or zone sees the same package a
  moment later. A Frigate zone's package sensor now goes with the camera that
  has the zone, so its tile shows that camera's picture.
