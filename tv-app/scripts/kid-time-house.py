"""The house side of scripts/tv-kid-time-emulator.sh (#364): run with the demo server's own
Python, inside its container, against its admin API on the loopback.

    kid-time-house.py setup                 Robin, Sky (PIN 4321) and Kai (no limit), a grown-up
                                            PIN (1234), and a TV of its own, asking who's watching
    kid-time-house.py token                 that TV's token (a made-up house's)
    kid-time-house.py give robin 7 [chores] Robin starts the day over with 7 minutes
    kid-time-house.py apps robin blocked PKG...   (or free; none: no marks)
    kid-time-house.py used robin            the seconds the server has counted today
    kid-time-house.py config JSON           part of that TV's own settings
    kid-time-house.py state                 what that TV last said of itself
    kid-time-house.py family 8              as many kids on the picker (0: the family again)
    kid-time-house.py live                  a wall puts Live TV's first channel on that TV
    kid-time-house.py streams               Live TV's picture and sound, which the demo's Tunarr
                                            hasn't got: an HLS channel made with ffmpeg, the rest of
                                            Tunarr passed on, on 127.0.0.1:8038 until stopped
    kid-time-house.py tunarr PORT           where the server finds Tunarr (8038; the demo's: 8037)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

TV = "kids-tv"   # its own: the demo's TV has a stand-in holding its socket (demo/run.py)
TOKEN = Path("/tmp/kids-tv-token")  # noqa: S108 - inside the demo's container
KIDS = {"robin": "Robin", "sky": "Sky", "kai": "Kai"}


def admin() -> httpx.Client:
    c = httpx.Client(base_url="http://127.0.0.1:8080", timeout=30)
    r = c.post("/api/auth/login", json={"username": "demo", "password": "homeframe-demo"})
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def people(c: httpx.Client) -> dict[str, str]:
    """Each made-up kid's id, by their short name here."""
    found = {p["name"]: p["id"] for p in c.get("/api/people").json()["people"]}
    return {short: found[name] for short, name in KIDS.items() if name in found}


def rule(c: httpx.Client, person: str, minutes: int, chores: bool) -> None:
    c.put(f"/api/allowance/rules/{person}/tv", json={
        "person": person, "kind": "tv", "daily_minutes": minutes,
        "chores_first": chores}).raise_for_status()


def setup(c: httpx.Client) -> None:
    for name in KIDS.values():
        if name not in {p["name"] for p in c.get("/api/people").json()["people"]}:
            c.post("/api/people", json={"name": name, "kid": True}).raise_for_status()
    ids = people(c)
    # one chore due all day, for "chores first"
    c.put("/api/chores/setup/chores/robin-plants", json={
        "id": "robin-plants", "name": "Water the plants", "assignee": ids["robin"]}).raise_for_status()
    made = c.post("/api/tv-hub/tvs", json={"id": TV, "room": "living_room", "name": "Kids' TV"})
    made.raise_for_status()
    TOKEN.write_text(made.json()["token"])
    c.put("/api/auth/pin", json={"pin": "1234"}).raise_for_status()
    rule(c, ids["robin"], 60, False)
    rule(c, ids["sky"], 45, False)
    c.put(f"/api/allowance/tv/pins/{ids['sky']}", json={"pin": "4321"}).raise_for_status()
    c.put("/api/allowance/tv", json={"tvs": [TV], "apps": {}}).raise_for_status()
    print(json.dumps(ids))


def give(c: httpx.Client, person: str, minutes: int, chores: bool) -> None:
    """`minutes` left from now, or up to one more (minutes are given whole); 0 is none at
    all. Prints the seconds left."""
    rule(c, person, minutes, chores)
    day = c.get("/api/allowance").json()["today"][person]["tv"]
    used = day["used_s"] - (day["extra"] + day["earned"]) * 60
    if back := (-(-used // 60) if minutes else used // 60):
        c.post(f"/api/allowance/rules/{person}/tv/adjust",
               json={"minutes": back, "note": "again"}).raise_for_status()
    print(c.get("/api/allowance").json()["today"][person]["tv"]["left_s"])


def family(c: httpx.Client, size: int) -> None:
    """Made-up cousins until `size` kids are on the picker; 0 takes them away."""
    got = c.get("/api/people").json()["people"]
    for p in got:
        if not size and p["name"].startswith("Cousin "):
            c.delete(f"/api/people/{p['id']}").raise_for_status()
    for n in range(size - sum(1 for p in got if p.get("kid"))):
        c.post("/api/people", json={"name": f"Cousin {n + 1}", "kid": True}).raise_for_status()


def streams() -> None:
    """One HLS channel, a test picture and a 220 Hz tone, twenty minutes long."""
    top = Path(tempfile.mkdtemp())
    out = top / "stream" / "channels"
    out.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=15",  # noqa: S603, S607
                    "-f", "lavfi", "-i", "sine=f=220", "-t", "12", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-c:a", "aac",
                    "-f", "mpegts", str(out / "seg.ts")], check=True)
    body = "".join("#EXT-X-DISCONTINUITY\n#EXTINF:12.0,\nseg.ts\n" for _ in range(100))
    for n in range(1, 5):
        (out / f"00000000-0000-4000-8000-{n:012d}.m3u8").write_text(
            f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:12\n{body}#EXT-X-ENDLIST\n")

    class Files(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(top), **kwargs)

        def do_GET(self):
            if self.path.startswith("/stream/"):
                super().do_GET()
                return
            r = httpx.get("http://127.0.0.1:8037" + self.path, timeout=10)
            self.send_response(r.status_code)
            self.send_header("Content-Type", r.headers.get("content-type", "application/json"))
            self.send_header("Content-Length", str(len(r.content)))
            self.end_headers()
            self.wfile.write(r.content)

    ThreadingHTTPServer(("127.0.0.1", 8038), Files).serve_forever()


def main() -> None:
    what, *rest = sys.argv[1:]
    if what == "streams":
        streams()
        return
    if what == "token":
        print(TOKEN.read_text())
        return
    c = admin()
    if what == "setup":
        setup(c)
        return
    if what == "state":
        tvs = c.get("/api/tv-hub/tvs").json()
        tvs = tvs if isinstance(tvs, list) else tvs["tvs"]
        print(json.dumps(next(t for t in tvs if t["id"] == TV).get("state")))
        return
    if what == "config":
        r = c.put(f"/api/tv-hub/tvs/{TV}/config", json=json.loads(rest[0]))
        if r.is_error:
            sys.exit(r.text[:400])
        return
    if what == "family":
        family(c, int(rest[0]))
        return
    if what == "tunarr":
        c.put("/api/tunarr/config", json={"base_url": f"http://127.0.0.1:{rest[0]}"}).raise_for_status()
        # the sound as it is: an emulator has no AC-3, which Homeframe makes of it otherwise
        c.put("/api/tunarr/options", json={"convert_sound": False}).raise_for_status()
        return
    if what == "live":
        # as a wall's "On TV now" does it
        seen = c.get("/api/live-tv/channels").json()
        r = c.post("/api/live-tv/watch", json={
            "target": "Kids' TV",
            "channel": seen["groups"][0]["channels"][0]["id"]})
        print(r.text)
        return
    ids = people(c)
    person = ids[rest[0]]
    if what == "give":
        give(c, person, int(rest[1]), "chores" in rest[2:])
    elif what == "used":
        print(c.get("/api/allowance").json()["today"][person]["tv"]["used_s"])
    elif what == "apps":
        marks = {rest[1]: rest[2:]} if len(rest) > 1 else {}
        c.put("/api/allowance/tv", json={"tvs": [TV], "apps": {person: marks}}).raise_for_status()


if __name__ == "__main__":
    main()
