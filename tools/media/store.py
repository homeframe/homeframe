"""The app stores' pictures, made from the demo house on the in-browser demo.

    python3 store.py SITE_DIR OUT_DIR [--tv-shots DIR] [--only SIZE,...]

SITE_DIR is the built demo, as for record.py; `scripts/media-record.sh --store`
builds it and runs this in the recorder's image (tools/media/Dockerfile). Writes

  OUT_DIR/<store>/<size>/NN-<frame>.png   captioned screenshots, one story of six
  OUT_DIR/google/feature-graphic-1024x500/feature-graphic.png
  OUT_DIR/google/tv-banner-1280x720/tv-banner.png
  OUT_DIR/contact.png                     every picture on one sheet, to review

Each screenshot is one template (tools/media/store/): a headline and a line
under it, over the product's dark field, and the real screen below in a plain
rounded frame. The screens are the demo's own boards, opened alone at each
store size (no stage, no demo label), at the tour's fixed clock (tour.json)
with Math.random seeded, so a retake of the same demo looks the same. They are
taken in US English (Fahrenheit, US spelling). Nothing comes from a real house:
the demo's people and screens are made up (demo/house.py).

The TV's pictures are the Android TV app itself, which a browser cannot draw:
its own store screenshots, taken on an emulator in the app's built-in demo
house without its label (docs/store/graphics/README.md), are framed here the
same way. The home screen is left out: its row of films names a third-party
app. Apple TV pictures are not made here: the Apple TV app draws its own
screens (docs/APPLE-TV.md), so they have to come from the tvOS simulator.

Every file is checked: its exact size, no alpha channel (the stores refuse
transparency in screenshots) and under 8 MB (Play's limit).
"""

from __future__ import annotations

import argparse
import base64
import json
import struct
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "store"
sys.path.insert(0, str(HERE))
from record import pin_clock, serve, sync_playwright  # noqa: E402

MAX_BYTES = 8 * 1024 * 1024

SEED = """(() => { let a = 0x9e3779b9; Math.random = () => {
  a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; })();"""

#: The story, in order. `shot` names what the screen shows (SHOTS below);
#: `all` is the wall panel, a tablet and a phone together; `private` has no screen.
FRAMES = [
    ("01-every-screen", "Every screen in your home, one calm system",
     "Wall panels, tablets, phones and TVs, all in step.", "all"),
    ("02-at-a-glance", "Your whole home at a glance",
     "Lights, climate, music and who’s home, in one place.", "board"),
    ("03-front-door", "See who’s at the door",
     "When the doorbell rings, the camera comes up on your screens.", "doorbell"),
    ("04-music", "Music in every room",
     "Play one queue in any set of rooms, and follow it around the house.", "music"),
    ("05-family-day", "The family’s day",
     "Calendar, chores and bedtime routines everyone can follow.", "chores"),
    ("06-private", "Private by design",
     "Runs on your own server.", "private"),
]
PRIVATE_FACTS = ("Runs on a computer in your home", "No cloud account, no tracking", "Open source")

#: The Android TV app's own screenshots (docs/store/graphics/screenshots), framed.
TV_FRAMES = [
    ("01-music", "Music in every room", "Play one queue across the house from the couch.", "tv-music-mode.png"),
    ("02-morning", "A calm start to the day", "The weather, today’s plans and a last check before you leave.",
     "tv-morning-brief.png"),
    ("03-weather", "The weather, at a glance", "The next hours and the week ahead, in big type.", "tv-weather.png"),
    ("04-playlists", "Everyone’s playlists", "Pick a mix and start it in any room.", "tv-music-playlists.png"),
]

#: How a screen is opened: the demo board, the size it is shown at (CSS
#: pixels), its pixel density, and the frame it wears.
SCREENS = {
    "phone": {"as": "phone", "size": (440, 956), "scale": 3, "kind": "phone"},
    "ipad": {"as": "tablet", "size": (1032, 1376), "scale": 2, "kind": "tablet"},
    "tablet7": {"as": "tablet", "size": (800, 1280), "scale": 2, "kind": "tablet"},
    "tablet10": {"as": "tablet", "size": (1280, 800), "scale": 2, "kind": "tablet"},
    "wall": {"as": "wall", "size": (1920, 1080), "scale": 1.5, "kind": "wall"},
}

#: Every size: (store, folder, width, height, the screen it shows, the type's
#: size in units of the short side / 100: headline, subhead, top and bottom
#: margins, the gap above the screens, the words' measure as a share of the width).
SIZES = [
    ("apple", "iphone-6.9-1320x2868", 1320, 2868, "phone", 7.6, 3.3, 10.5, 6, 6, 0.9),
    ("apple", "ipad-13-2064x2752", 2064, 2752, "ipad", 6.0, 2.6, 8, 5, 5, 0.8),
    ("google", "phone-1080x1920", 1080, 1920, "phone", 6.9, 3.1, 8.2, 4.6, 5, 0.9),
    ("google", "tablet7-1200x1920", 1200, 1920, "tablet7", 6.6, 2.9, 8, 4.6, 5, 0.88),
    ("google", "tablet10-1920x1200", 1920, 1200, "tablet10", 5.6, 2.5, 5.2, 4.2, 3.6, 0.6),
]
TV_SIZES = [("google", "tv-1920x1080", 1920, 1080, 5.6, 2.5, 5, 4, 3.4, 0.6)]


def data_url(raw: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


def png_info(path: Path) -> tuple[int, int, int]:
    """Width, height and color type (2 = RGB, 6 = RGBA) from a PNG's header."""
    head = path.read_bytes()[:33]
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"store: {path} is not a PNG")
    width, height, _depth, color = struct.unpack(">IIBB", head[16:26])
    return width, height, color


def flatten(raw: bytes, out: Path) -> None:
    """The browser's PNG as 24-bit RGB, no alpha channel (the stores refuse it)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "png_pipe", "-i", "-",
                    "-pix_fmt", "rgb24", "-compression_level", "9", str(out)], input=raw, check=True)


class Studio:
    """The demo's boards opened alone, and the store template around them."""

    def __init__(self, browser, base: str, spec: dict, site: Path) -> None:
        self.browser = browser
        self.base = base
        self.spec = spec
        self.theme = json.loads((site / "demo" / "themes" / "artifact.json").read_text())
        fonts = sorted((site / "demo" / "assets").glob("plus-jakarta-sans-latin-*.woff2"))
        if not fonts:
            raise SystemExit("store: the built demo has no Plus Jakarta Sans")
        self.css = Template((TEMPLATES / "store.css").read_text()).safe_substitute(
            font=data_url(fonts[0].read_bytes(), "font/woff2"))
        self.layout = (TEMPLATES / "layout.js").read_text()
        self.lockup = data_url((site / "demo" / "brand" / "lockup-dark.svg").read_bytes(), "image/svg+xml")
        self.cache: dict[tuple[str, str], str] = {}
        self.page = browser.new_page()

    # --- the screens ----------------------------------------------------------

    def screen(self, name: str, shot: str) -> str:
        """One screen of the demo house, as a data URL (taken once, kept)."""
        key = (name, shot)
        if key not in self.cache:
            self.cache[key] = data_url(self._take(SCREENS[name], shot))
            print(f"store: took {name} {shot}")
        return self.cache[key]

    def _take(self, screen: dict, shot: str) -> bytes:
        width, height = screen["size"]
        ctx = self.browser.new_context(viewport={"width": width, "height": height},
                                       device_scale_factor=screen["scale"], has_touch=True,
                                       locale="en-US", timezone_id=self.spec["timezone"],
                                       reduced_motion="no-preference")
        ctx.add_init_script(SEED)
        page = ctx.new_page()
        page.on("pageerror", lambda e: print(f"store: page error: {e}"))
        page.clock.install(time=datetime.fromisoformat(self.spec["clock"]))
        # The board page alone: the demo's own server runs inside it, and no demo
        # label or stage is drawn (those are the landing page's, around its frames).
        page.goto(f"{self.base}/demo/dashboards/livingroom-window?as={screen['as']}"
                  f"&theme=artifact&device=wall&phase=day")
        page.locator(".hd-canvas > *").first.wait_for(timeout=30000)
        # The look the demo's stage posts to its frames: the house's theme by day.
        page.evaluate("(t) => window.postMessage({ type: 'homeframe:preview', theme: t, phase: 'day' },"
                      " location.origin)", self.theme)
        page.wait_for_timeout(2500)
        # The song's name shows by the clock for its first seconds, over the
        # time: wait it out, so the board is at rest.
        for _ in range(120):
            if not page.evaluate("() => [...document.querySelectorAll('.hd-win__track-text')]"
                                 ".some((e) => e.offsetParent && e.getBoundingClientRect().width > 0)"):
                break
            page.wait_for_timeout(100)
        if shot == "doorbell":
            for _ in range(60):
                if page.evaluate("() => Boolean(window.__demo && window.__demo.panelOpen())"):
                    break
                page.wait_for_timeout(100)
            page.evaluate("() => window.__demo.fire('doorbell', { text: '' })")
        elif shot == "music":
            self._menu(page, "music-mode")
            page.get_by_text("Every room", exact=True).first.click()
            page.wait_for_timeout(500)
            page.get_by_text("Start music mode", exact=True).first.click()
        elif shot == "chores":
            self._menu(page, "chores")
            page.get_by_text("Jamie", exact=True).first.click()  # the child with a chart and a bedtime routine
        page.wait_for_timeout(3000)
        raw = page.screenshot()
        ctx.close()
        return raw

    @staticmethod
    def _menu(page, entry: str) -> None:
        page.locator(".hd-win__more").first.click()
        page.wait_for_timeout(800)
        page.locator(f'[data-entry="{entry}"]').first.click()
        page.wait_for_timeout(2000)

    # --- the pictures ---------------------------------------------------------

    def render(self, out: Path, width: int, height: int, body: str, measures: dict, layout: dict | None) -> None:
        html = Template((TEMPLATES / "frame.html").read_text()).substitute(
            css=self.css, body=body, w=width, h=height, **{k: f"{v:.1f}" for k, v in measures.items()})
        page = self.page
        page.set_viewport_size({"width": width, "height": height})
        page.set_content(html)
        page.evaluate("() => document.fonts.ready")
        if layout:
            page.add_script_tag(content=self.layout)
            page.evaluate("(s) => window.placeScreens(s)", layout)
            page.evaluate("""() => Promise.all([...document.images].map((i) => i.decode().catch(() => null)))""")
        page.wait_for_timeout(200)
        flatten(page.screenshot(), out)
        check(out, width, height)

    def frame(self, out: Path, size: tuple, headline: str, subhead: str, items: list[dict], mode: str) -> None:
        width, height, hl, sub, top, bottom, gap, measure = size
        unit = min(width, height) / 100
        measures = {"u": unit, "hl": hl * unit, "sub": sub * unit, "top": top * unit,
                    "bottom": bottom * unit, "gap": gap * unit, "measure": measure * width}
        if mode == "private":
            body = Template((TEMPLATES / "private.html").read_text()).substitute(
                lockup=self.lockup, headline=headline, subhead=subhead,
                fact1=PRIVATE_FACTS[0], fact2=PRIVATE_FACTS[1], fact3=PRIVATE_FACTS[2])
            self.render(out, width, height, body, measures, None)
            return
        body = Template((TEMPLATES / "shot.html").read_text()).substitute(
            headline=headline, subhead=subhead, devices="")
        self.render(out, width, height, body, measures, {"mode": mode, "items": items})

    def item(self, name: str, shot: str) -> dict:
        screen = SCREENS[name]
        w, h = screen["size"]
        return {"src": self.screen(name, shot), "aspect": w / h, "kind": screen["kind"]}


def check(path: Path, width: int, height: int) -> None:
    w, h, color = png_info(path)
    size = path.stat().st_size
    problems = []
    if (w, h) != (width, height):
        problems.append(f"{w}x{h}, not {width}x{height}")
    if color != 2:
        problems.append(f"color type {color}, not RGB without alpha")
    if size > MAX_BYTES:
        problems.append(f"{size / 1e6:.1f} MB, over 8 MB")
    if problems:
        raise SystemExit(f"store: {path}: " + "; ".join(problems))
    print(f"store: {path.relative_to(path.parents[2])}  {w}x{h} RGB {size / 1e6:.2f} MB")


def contact_sheet(studio: Studio, out: Path, files: list[Path]) -> None:
    """Every picture, grouped by size, on one sheet to review at a glance."""
    groups: dict[str, list[Path]] = {}
    for f in files:
        groups.setdefault(f"{f.parent.parent.name} / {f.parent.name}", []).append(f)
    rows = []
    for title, members in groups.items():
        thumbs = []
        for f in members:
            w, h, _ = png_info(f)
            height = 300 if h >= w else 220
            thumbs.append(f'<figure style="margin:0"><img src="{f.resolve().as_uri()}" '
                          f'style="height:{height}px;width:{height * w / h:.0f}px;display:block;border-radius:6px;'
                          f'box-shadow:0 0 0 1px rgba(234,238,244,.14)"><figcaption style="font-size:13px;'
                          f'color:#8e9aa8;margin-top:6px">{f.stem}</figcaption></figure>')
        rows.append(f'<section style="margin-bottom:34px"><h2 style="font-size:19px;font-weight:650;'
                    f'margin:0 0 12px">{title}</h2><div style="display:flex;flex-wrap:wrap;gap:16px">'
                    f'{"".join(thumbs)}</div></section>')
    html = (f'<!doctype html><html><head><meta charset="utf-8"><style>{studio.css}</style></head>'
            f'<body style="width:auto;height:auto;overflow:visible;padding:36px;background:#0b0e13">'
            f'<h1 style="font-size:28px;margin-bottom:26px">Homeframe store pictures</h1>{"".join(rows)}</body></html>')
    sheet = out.with_suffix(".html")
    sheet.write_text(html)
    page = studio.page
    page.set_viewport_size({"width": 2200, "height": 1000})
    page.goto(sheet.as_uri())
    page.evaluate("""() => Promise.all([...document.images].map((i) => i.decode().catch(() => null)))""")
    flatten(page.screenshot(full_page=True), out)
    sheet.unlink()
    print(f"store: {out.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--tv-shots", type=Path, default=None,
                        help="the Android TV app's screenshots (docs/store/graphics/screenshots); none: no TV pictures")
    parser.add_argument("--only", default="", help="these size folders only (a comma list)")
    args = parser.parse_args()
    spec = json.loads((HERE / "tour.json").read_text())
    pin_clock(spec, args.site)
    only = [s for s in args.only.split(",") if s]
    want = lambda folder: not only or folder in only  # noqa: E731
    made: list[Path] = []
    server, base = serve(args.site)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--hide-scrollbars",
                                           "--allow-file-access-from-files"])
        studio = Studio(browser, base, spec, args.site)
        for store, folder, width, height, name, *measures in SIZES:
            if not want(folder):
                continue
            for stem, headline, subhead, shot in FRAMES:
                out = args.out / store / folder / f"{stem}.png"
                if shot == "all":
                    items = [studio.item("wall", "board"), studio.item("tablet7", "board"),
                             studio.item("phone", "board")]
                    mode = "all"
                elif shot == "private":
                    items, mode = [], "private"
                else:
                    items, mode = [studio.item(name, shot)], "single"
                studio.frame(out, (width, height, *measures), headline, subhead, items, mode)
                made.append(out)
        if args.tv_shots:
            for store, folder, width, height, *measures in TV_SIZES:
                if not want(folder):
                    continue
                for stem, headline, subhead, file in TV_FRAMES:
                    source = args.tv_shots / file
                    w, h, _ = png_info(source)
                    item = {"src": data_url(source.read_bytes()), "aspect": w / h, "kind": "tv"}
                    out = args.out / store / folder / f"{stem}.png"
                    studio.frame(out, (width, height, *measures), headline, subhead, [item], "single")
                    made.append(out)
        if want("feature-graphic-1024x500"):
            out = args.out / "google" / "feature-graphic-1024x500" / "feature-graphic.png"
            body = Template((TEMPLATES / "feature.html").read_text()).substitute(
                lockup=studio.lockup, headline="Every screen in your home, one calm system.",
                subhead="Wall panels, tablets, phones and TVs, run from your own server.", devices="")
            studio.render(out, 1024, 500, body, {"u": 5, "hl": 37, "sub": 18, "top": 0, "bottom": 0, "gap": 0,
                                                 "measure": 430},
                          {"mode": "box", "items": [studio.item("wall", "board")], "left": 520, "top": 78,
                           "width": 600})
            made.append(out)
        if want("tv-banner-1280x720"):
            out = args.out / "google" / "tv-banner-1280x720" / "tv-banner.png"
            body = Template((TEMPLATES / "banner.html").read_text()).substitute(lockup=studio.lockup, line="for TV")
            studio.render(out, 1280, 720, body, {"u": 7.2, "hl": 40, "sub": 20, "top": 0, "bottom": 0, "gap": 0,
                                                 "measure": 1280}, None)
            made.append(out)
        if made and not only:
            contact_sheet(studio, args.out / "contact.png", made)
        browser.close()
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
