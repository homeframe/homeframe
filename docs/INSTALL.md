# Install the server

A few minutes with the published image, plus its download.

## Before you start

- A machine that stays on, on the same home network as your screens, with
  [Docker](https://docs.docker.com/engine/install/) and the Docker Compose
  plugin (`docker compose version` should answer). A Linux host is what this is
  tested on. See [Known limits](#known-limits) for Docker Desktop and ARM.
- Home Assistant running, and its address (for example
  `http://homeassistant.local:8123`). No Home Assistant? Homeframe still works,
  as a calendar, weather and photo frame: see
  [Without Home Assistant](STANDALONE.md).

## In Home Assistant (easiest)

If your Home Assistant runs add-ons (Home Assistant OS or Supervised): Settings
→ Apps → Install app → ⋮ → **Repositories** (older versions: Settings → Add-ons →
Add-on store → ⋮ → Repositories), add this repository's URL,
install **Homeframe**, start it and press **Open Web UI**: the admin opens
inside Home Assistant, already signed in and connected to it, and the guided
setup does the rest. (Screens reach it on port 8095. Music Assistant also
uses 8095: when another app has the port, Homeframe picks a free one, such as
8541, and the admin's home page says which. To choose it yourself, change it
under the app's Configuration → Network.) The steps
below are for running it with Docker instead.

## 1. Get it and start it

The published image (x86-64 or ARM, signed, with the TV and tablet apps
inside) is the quickest start:

```bash
mkdir homeframe && cd homeframe
curl -fsSL -o compose.yml https://raw.githubusercontent.com/homeframe/homeframe/main/deploy/compose.release.yml
docker compose up -d
```

There is nothing to configure here. The time zone comes from Home Assistant
(until it is connected, from the browser that makes the first account; it is remembered, so a server that restarts before Home Assistant is back
keeps the house's time), and passwords, tokens and network settings are typed into the admin, which
keeps them encrypted. To pin a version, set
`HOMEFRAME_IMAGE=ghcr.io/homeframe/homeframe:<version>` in a `.env` file
next to `compose.yml`. The same file has the optional updater helper for
one-tap updates from the admin ([Updating Homeframe](help/server-updates.md)).

### Or build it from source

```bash
git clone https://github.com/homeframe/homeframe.git homeframe
cd homeframe
docker compose up -d
```

The first run builds the image (a minute or two; longer on a small machine).
A source build has no TV or tablet app inside: download the APKs from the
release page and upload them in the admin when you add a TV or tablet.
(`.env.example` lists the few things you *can* set, such as a different port.)

## 2. Check it is up

```bash
docker compose ps          # server should say "healthy" after ~30 seconds
curl http://localhost:8080/healthz
```

`/healthz` answers as long as the server is running. To watch whether Home
Assistant and the screens are working too, see [Monitoring](MONITORING.md).

## 3. Open the admin

Do this right after starting it. Until the first account exists, whoever
reaches the port first can make it, so don't open the port to the internet or
a reverse proxy before then.

Go to **http://&lt;server&gt;:8080/admin**, where `<server>` is the machine's
name or IP address.

1. **Welcome** asks for the first account: a username, your name, and a
   password of at least 12 characters. This account is the admin. Nobody else
   can create one — the page closes for good once it exists. Homeframe starts
   in that browser's language when it has words for it (change it under
   **Settings → Language and units**). Opened from
   outside your home network, the form also asks for a **setup code**: the
   server prints it in its log when it starts with no account
   (`docker logs homeframe`, or `docker compose logs homeframe`), and a restart
   prints a new one.
2. **Guided setup** opens next (it lives under **Settings → System → Run setup again** if you
   ever want it again). It gets one screen working first:
   - **Home Assistant** — type its address and press **Sign in with Home Assistant**.
     (A long-lived access token also works: **Use a long-lived token instead**.)
     No Home Assistant? Answer **I don't use it** to the question above the form
     ([Without Home Assistant](STANDALONE.md)). *Find it* asks the network for
     Home Assistant; from inside Docker it often finds nothing, so typing the
     address is normal.
   - **Your first room** — the room the first screen is in. Have everything ready?
     **Connect my systems now** does the connections first.
   - **Your first screen** — open `http://<server>:8080/pair` in the screen's
     browser. It shows a code and appears in the guide: press **Set it up**. A
     Pi, the tablet app or a TV: see [ADD-A-SCREEN.md](ADD-A-SCREEN.md) or
     [ADD-A-TV.md](ADD-A-TV.md).
   - **Its board** — a ready-made board from what is in the room. Keep it, or start blank.
   - **Try it** — with Home Assistant, **Ring a test doorbell** rings that screen; without
     it, **Dinner's ready** puts a message on it.

After **Done**, the rest is there when you want it, each step optional: other
rooms (your Home Assistant areas), people and their sign-ins, **What do you
have?** with its connections (Frigate, Immich, Plex and Overseerr, Music
Assistant, MQTT, Mealie), and pictures. Change any board later under
**Rooms → a room → Tiles & scenes**.

## Ports

| Port | What | Needed |
| --- | --- | --- |
| 8080 | The admin, the screens and the API (`HOMEFRAME_PORT` in `.env`) | Always |
| 8520 | The Android TV app's connection (`HOMEFRAME_TV_PORT`) | Only with TVs |
| 5353/udp | Network discovery (finding Home Assistant and new Pis; the **announce** service) | Nothing to open |
| 80, 443 | The optional HTTPS proxy (`tls` profile) | Only if you use it |

The server uses the host's network directly (`network_mode: host`), so these
are ports on the machine itself — there is no port mapping to change. To use
different ones, set `HOMEFRAME_PORT` / `HOMEFRAME_TV_PORT` in `.env`. If
another program already has one, the server stops with a line naming the port
and the setting to change (`port_in_use`) rather than starting half-way.

## The data volume

Everything the server knows — boards, screens, rooms, people, photos, the TV
records and the encrypted passwords and tokens — is in one Docker volume,
`homeframe_homeframe-data` with the published image's `compose.yml`, or
`<folder>_homeframe-data` for a source build (`homeframe_homeframe-data` if
you cloned into `homeframe/`), mounted at `/data` in the container. Removing the containers keeps it;
`docker compose down -v` deletes it. Back it up:
[BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md).

## The announce service

`docker compose up` also starts a small second container, **announce**. It
tells the screens "the server is here" on your network (mDNS, like a printer
advertising itself), so a Raspberry Pi whose server's address changes finds it
again by itself — you never need to give the server a fixed IP address.

Like the server it runs on the **host's network**, because a container on
Docker's private network cannot send these announcements to your home network.
It opens no ports and holds no data; it only announces the host's own addresses
and the port numbers. If you change `HOMEFRAME_PORT`, it follows.

**More than one network at home.** These announcements stay on the network
they are made on. A screen on another one (Wi-Fi on its own subnet, a VLAN for
smart home devices) is still found three ways, none of which you set up:

- every Raspberry Pi and mini PC screen that is already adopted announces the
  server's address on its own network (`_homeframe._tcp` with `relay=1` and
  the address in `url=`), and so does Home Assistant with the Homeframe
  integration. On by default; Settings → System → Wall screens →
  **Help new screens find Homeframe** turns it off;
- a new screen asks DNS for `homeframe`, `homeframe.<your search domain>` and
  `homeframe.local` on port 8080 (no network is scanned);
- the screen's **Type the address instead**, with the address Add a screen
  shows.

A found address, however it was found, is only where a screen asks. Adoption
decides what it trusts ([ADD-A-SCREEN.md](ADD-A-SCREEN.md)). The screens still
have to be allowed to reach the server's port across your networks.

## HTTPS and reverse proxies

Plain HTTP on your home network works. For HTTPS — needed if you reach the
admin from outside the house — put a reverse proxy in front (Nginx Proxy
Manager, Traefik, Caddy, …) pointing at port 8080, with WebSockets allowed.
Then, in the admin, open **Settings → Network & sign-in** and set:

- **Reverse proxy address** — the proxy's IP address, so the server believes
  what it says about the real visitor. Without it every outside visitor looks
  like the proxy, and one stranger's wrong passwords could lock your account
  for everyone.
- **Secure cookies** — tick it once the admin is reached over https.
- **Names this server answers to** — every name and address the screens and
  the proxy use, including the one you are on now (the page refuses a list that
  would lock you out). Finishing the guided setup fills it with the names
  you and your paired screens have used so far, and shows them; add the proxy's
  name here. Empty accepts any name, and Home lists it as still to finish.
  Loopback (`127.0.0.1`, `localhost`) and the Home Assistant add-on's own page
  always work, so the container's health check is never refused.
- **Home networks** — your home's address ranges, for example
  `192.168.1.0/24`. Phones on these see the guest board, and "at home" presence
  rules work.

Some of these apply at once; for the rest the page says a restart is owed:
`docker compose restart server`.

If the proxy already makes phones sign in (Authelia or similar), Homeframe can
take that sign-in instead of asking again: see
[PROXY-SIGN-IN.md](PROXY-SIGN-IN.md).

A built-in Caddy proxy for HTTPS on your home network only is included as the
`tls` profile (`docker compose --profile tls up -d`, with `HOMEFRAME_HOSTNAME` set
in `.env`, and `HOMEFRAME_TLS` set to your email for a Let's Encrypt certificate);
it is in both `docker-compose.yml` and the quick-start `compose.yml`. See
[HTTPS and your own domain](help/https-and-domain.md) and [Known limits](#known-limits).

## What stays in `.env`

Everything a household sets is in the admin. The environment keeps only how
the server is run; none of these needs changing on a normal install. A
`HADASH_` name still works for each, and the `HOMEFRAME_` one wins.

| Variable | What |
| --- | --- |
| `HOMEFRAME_PORT`, `HOMEFRAME_TV_PORT` | The ports (above). `HOMEFRAME_HOST` is the address listened on, `0.0.0.0` |
| `TZ` | Only to override the time zone; unset, Home Assistant's is used |
| `HOMEFRAME_LOG_LEVEL`, `HOMEFRAME_LOG_FORMAT` | `info` / `json`; `debug` or `console` for troubleshooting |
| `HOMEFRAME_DATA_DIR` | The data folder in the container, `/data` |
| `HOMEFRAME_RUNTIME_DIR`, `HOMEFRAME_ADMIN_DIR`, `HOMEFRAME_PLUGINS_DIR`, `HOMEFRAME_AGENT_DIR`, `HOMEFRAME_TV_DATA`, `HOMEFRAME_TV_APK_DIR`, `HOMEFRAME_TV_BUNDLED`, `HOMEFRAME_TABLET_DATA`, `HOMEFRAME_TABLET_APK_DIR` | Where the image keeps its parts; set by the image |
| `HOMEFRAME_SCAN_SOCKET`, `HOMEFRAME_ANNOUNCE`, `HOMEFRAME_ANNOUNCE_PORT`, `HOMEFRAME_ANNOUNCE_TV_PORT`, `HOMEFRAME_LOOP_WATCHDOG` | Wiring between the containers; set by `docker-compose.yml` and the add-on |
| `HOMEFRAME_SESSION_COOKIE_NAME`, `HOMEFRAME_LOGIN_MAX_ATTEMPTS`, `HOMEFRAME_LOGIN_WINDOW_SECONDS`, `HOMEFRAME_SERVICE_CALL_MAX_PER_MINUTE`, `HOMEFRAME_STREAM_NEGOTIATIONS_PER_MINUTE`, `HOMEFRAME_HA_RECONNECT_INITIAL_SECONDS`, `HOMEFRAME_HA_RECONNECT_MAX_SECONDS`, `HOMEFRAME_HA_REQUEST_TIMEOUT_SECONDS` | Safety limits and timings, with defaults meant to be left alone |
| `HOMEFRAME_TRUSTED_LOCAL_CIDRS`, `HOMEFRAME_ALLOWED_HOSTS`, `HOMEFRAME_TRUSTED_PROXY_IPS`, `HOMEFRAME_ALLOWED_EMBED_HOSTS`, `HOMEFRAME_COOKIE_SECURE`, `HOMEFRAME_SESSION_MAX_AGE_SECONDS`, `HOMEFRAME_SCAN_CIDRS` | Starting values only: **Settings → Network & sign-in** replaces them |
| `HOMEFRAME_IMAGE`, `HOMEFRAME_REPOSITORY`, `HOMEFRAME_INSTALL`, `HOMEFRAME_UPDATES_DIR` | What the image is and where its releases are, for **Settings → System → Updates**; set by the release image ([Updating Homeframe](help/server-updates.md)) |
| `HOMEFRAME_CRASH_REPORT_DSN` | Optional, for self-hosters: a Sentry DSN that **Send anonymous crash summaries** may send to. Unset, nothing is sent ([Reporting a problem](help/report-a-problem.md)) |
| `IMMICH_URL`, `IMMICH_KEY_FILE`, `HUB_LAN_URL`, `HA_TV_TOKEN_FILE` | From the old TV hub, copied in once (Settings → Connections → Immich, Settings → Network & sign-in → TVs) and then unused |

The TV hub's hand-made `bridge-token` and `activity-webhook` files are copied
into **Settings → Network & sign-in → TVs** the same way, once.

## Going back a version

First take a volume copy of the data as it is now
([BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md#the-volume-copy)).

- **With the updater helper:** **Settings → System → Updates → Roll back**,
  for 30 days after an update ([Updating Homeframe](help/server-updates.md)).
- **The published image, by hand:** in `.env` beside `compose.yml`, set
  `HOMEFRAME_IMAGE=ghcr.io/homeframe/homeframe:<version>` (the release page
  lists the versions), then:

  ```bash
  docker compose pull server announce
  docker compose up -d server announce
  ```

  Remove the line again, or set it to a newer version, to move forward.
- **A source build:** [Upgrade → Going back a version](UPGRADE.md#going-back-a-version).
- **The Home Assistant app:** restore the backup Home Assistant took as it
  updated the app (Settings → System → Backups in Home Assistant).

A newer version may have brought some records forward to a format the older
one cannot read. The older version then refuses them with a message saying
the data is newer than it supports. In that case, stop the server, restore
the volume copy you took **before** the update, and start the older version.

## Removing Homeframe

1. **Keep a copy first** if you may come back: a backup file and a volume
   copy ([BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md)).
2. **Stop and remove the containers**, from the folder with `compose.yml`
   (or the cloned repository):

   ```bash
   docker compose --profile tls --profile updater down
   ```

   This keeps the data volume. To delete the data too (boards, screens,
   photos list, the encrypted passwords and tokens), add `-v`. Nothing else
   on the machine is changed.
3. **Remove the images and the folder**: `docker image ls | grep homeframe`
   lists them; `docker image rm <name>` each one, then delete the folder.
4. **In Home Assistant**, remove the Homeframe integration under Settings →
   Devices & services if you added it. The Home Assistant app is removed from
   its own page (**Uninstall**).
5. **The screens** keep showing that the server cannot be reached. Uninstall
   the Homeframe app from tablets, phones and TVs like any other app. A tablet
   that was made the *device owner* (lockdown) can only be freed by a factory
   reset. A Raspberry Pi keeps the Homeframe agent until its card is written
   again.

## Known limits

- **ARM servers** (a Raspberry Pi or an ARM NAS as the server): the image uses
  Debian's own `adb` there, which has not yet been tried against a TV. Walls,
  tablets and phones are unaffected.
- **Docker Desktop (Mac, Windows)**: host networking there does not reach your
  home network the way it does on Linux, so screens may not find the server by
  name. Typing its address works; a Linux machine is the tested setup.

## Next

- [Add a screen](ADD-A-SCREEN.md) · [Add a TV](ADD-A-TV.md)
- [Back up](BACKUP-AND-RESTORE.md) · [Upgrade](UPGRADE.md)
