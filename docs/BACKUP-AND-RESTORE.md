# Back up and restore

There are two kinds of backup. Keep both: together they are a full restore,
and neither alone is.

| | **Backup file** (from the admin) | **Volume copy** (from the host) |
| --- | --- | --- |
| Boards, screens, TVs and their settings, rooms, people, rules, alerts, screensavers, albums, connection addresses | Yes | Yes |
| Installed custom tiles (their code, and the gallery's signature on one from the gallery) | Yes | Yes |
| Games people made (their code) | Yes | Yes |
| The picture files and uploaded manuals themselves | A list of them only | Yes |
| Passwords and tokens (Home Assistant, Frigate, MQTT, …) and screen keys | **No** — left out on purpose | Yes, encrypted, **with the key that opens them** |
| Safe to keep anywhere (cloud, email, git) | Yes | **No** — keep it private |

## The backup file

**Settings → Backups → Everything as one file → Download backup.** A `.json` file
you can keep anywhere, because it holds no credentials. It has everything
else Homeframe keeps: boards, screens, rooms, people, rules and alerts, and
every feature's settings (alarms, sleep, e-ink displays, cook mode, music
mode, chores, household records, the TVs and their notes), and the code of
every installed custom tile and every game people made. Only the sign-in accounts, API tokens
and invite links stay behind.

### The nightly backup

Homeframe also makes this file by itself, each night at 03:00 by default, and
keeps the last 7 in a `backups` folder beside its data (readable only by the
server). **Settings → Backups → Nightly backup** turns it on or off, moves its
time, says when the next and last ones are and who last downloaded a backup,
and lets you download any of the 7. Those copies sit on the same disk as
everything else, so they help when a change goes wrong, not when the disk
does: keep the volume copy below, or download one now and then.

The same page can export or import **a single dashboard** (it arrives as a
draft), and shows the **Audit trail** of sensitive changes.

### Restoring it

**Settings → Backups → Restore from a file**, choose **Merge** or **Replace**, then
**Choose a backup file…**.

- **Merge** keeps what is here and adds the file's records.
- **Replace** makes each part of the server match the file.

The result lists what was restored and any picture files or manuals it
expected but could not find. Onto a **new** server, afterwards: enter the Home Assistant token
again under **Settings → Connections** (and any other connection's password or
key), and set each wall and TV up again under **Screens** — their keys were not
in the file. Onto the **same** server, screens keep working. When the result
says a restart is needed, restart Homeframe so alarms, sleep and cook mode read
what was restored.

Custom tiles come back with the boards. A tile's code is installed again only
when it still has the fingerprint its boards approved, so a file whose tile
code was changed can't run on a board under the old approval: that tile is
skipped and listed as a problem. A tile from the gallery counts as reviewed
again only if its signature still checks out. A restore never removes a tile
already installed here. If a board still has a tile that isn't installed (a
file made by 0.5.0 or earlier, or a skipped tile), the result names the tile
and its board: install it again under **Design → Custom tiles**.

Games people made come back too. Each one is checked like a file you add by
hand, and one whose code was changed is skipped and listed as a problem. A game
here with the same id is replaced by the backup's; the others stay.

## The volume copy

Everything is in one Docker volume: `homeframe_homeframe-data` with the
published image's `compose.yml` (it names its project `homeframe`, whatever
the folder), `<folder>_homeframe-data` for a source install
(`homeframe_homeframe-data` if you cloned into `homeframe/`). `docker volume
ls` shows it. Copy it while the server runs:

```bash
mkdir -p ~/homeframe-backups && chmod 700 ~/homeframe-backups
docker run --rm -v homeframe_homeframe-data:/data:ro -v ~/homeframe-backups:/out alpine:3 \
  sh -c 'tar czf /out/homeframe-data-$(date +%F).tgz -C /data . && chmod 600 /out/*.tgz'
```

`deploy/homeframe-backup.sh` does the same with a retention period, and
`deploy/homeframe-backup.timer` runs it nightly under systemd.

### Restoring it

```bash
docker compose stop server
docker run --rm -v homeframe_homeframe-data:/data -v ~/homeframe-backups:/in alpine:3 \
  sh -c 'rm -rf /data/* && tar xzf /in/homeframe-data-2026-01-31.tgz -C /data && chown -R 10001:10001 /data'
docker compose start server
```

(10001 is the user the server runs as inside the container.)

## Moving to a new server

Set Homeframe up on the new machine the way you installed it, and run
`docker compose up -d` once (it creates the volume):

- **The published image:** copy the folder with `compose.yml` and, if you made
  one, its `.env` (or download `compose.yml` again as in
  [INSTALL.md](INSTALL.md)). Set `HOMEFRAME_IMAGE` in `.env` to the version the
  old server ran, so the data is opened by the same version; update after.
- **From source:** clone the repository, check out the commit the old server
  ran, and copy its `.env` if you made one.

Then restore the **volume copy** as above. Wall screens (Raspberry Pi and mini PC) on the same network
find the new address by themselves through the announce service. A browser
screen or tablet that was opened on the old address needs the new one: issue a
**New token** for it under **Screens** and open the new kiosk URL.
