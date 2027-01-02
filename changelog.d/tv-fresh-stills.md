- **Camera pictures on TVs are never an old copy:** when Frigate is reached
  through a reverse proxy that caches pictures (Nginx Proxy Manager's "Cache
  Assets" does, for 30 minutes), the Cameras page and camera alerts on a TV
  could show one old frame while saying LIVE. Each picture is now asked for
  fresh.
