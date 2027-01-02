# Small ESP32 touchscreens

A $20 to $60 ESP32 touch panel on the wall as a **room remote**: the time, the
date, the weather, the alert of the moment, and the room's main controls.
Homeframe writes the [ESPHome](https://esphome.io) configuration for it, and
you install it from ESPHome, once: after that the screen takes the room's
lights, names, language, colors and brightness from Homeframe while it runs
([what takes an install](#what-changes-by-itself-and-what-takes-an-install)).

Everything below is under **Screens → Add a screen → Small touchscreen** in
the admin. It is the optional feature `esp_touchscreens`
([FEATURES.md](FEATURES.md)), registered the way e-ink displays are: its
**Small touchscreens** tab under Screens shows while the feature is on.

## Status: beta, one board reported working

What has been done so far:

- Every config Homeframe writes is checked by ESPHome's own checker
  (`esphome config`, ESPHome **2026.12.2**) for every board, with a full room,
  a bare room, a room with no lights, long and non-English names, a house in
  Arabic, rooms named in Chinese and Japanese, Hebrew, Arabic and Korean names
  in an English house, and a house without Home Assistant. CI runs the check
  on every change to the generator.
- A full room's config for each board was also **compiled** to firmware with
  ESPHome 2026.11.3 (ESP-IDF 5.5.6) on 2026-12-12: about 1.3 MB, well inside
  the boards' flash. Compiling proves the code builds, not that the panel
  lights up.
- The 2.8" cheap yellow display (all three versions) and the M5Stack Tab5
  were added on 2026-12-13 the same way: checked, and a full room's config
  **compiled, not yet run on a real board** (sizes below).
- Every board was compiled again with ESPHome 2026.12.2 on 2027-01-02, for the
  config as it is now.
- **The Guition 4" works on a real board**: an owner installed it on
  2026-12-20 (ESPHome 2026.12.1) and the picture, the clock, an alert and the
  buttons draw as they should ([#286](https://github.com/homeframe/homeframe/issues/286)).
- **The LCDwiki ES3C28P's hardware definition was run on a real board** by its
  owner on 2026-12-22 (ESPHome 2026.12.2): the picture, its colors, its
  orientation (USB-C on the left) and touch, which lands under the finger.
  That was a test page with the same display, touch and backlight blocks, not
  yet a full Homeframe room.
- **Changing a running screen (#398) has not been run on a real board.** The
  config changed a great deal for it on 2027-01-02. It was compiled for every
  board, and drawn by ESPHome on a computer against a demo house, where
  settings were changed while it ran ([below](#firmware-size)). The reports
  above are of the config before that.
- **The others have not been reported yet**, and we do not own any of them.
  The pins are copied from the sources below, not measured.

**Testers wanted.** If you have one of these boards, please install the config
and [file a device report](HARDWARE.md#report-a-device): the board (and its
revision, if it is printed on it), your ESPHome version, a photo of the
screen, and what worked and what did not (the picture, the colors, touch, the
backlight at night, each kind of button). A config that does not compile or a
blank panel is just as useful to hear about. Each board stays "Beta, not yet
reported" in [HARDWARE.md](HARDWARE.md) until someone has.

## The boards

| Board | Panel | Touch | Where the hardware definition comes from (read 2026-12-12) |
|---|---|---|---|
| **Guition ESP32-S3-4848S040** | 4", 480×480, ST7701S | GT911 | [ESPHome device database](https://devices.esphome.io/devices/Guition-ESP32-S3-4848S040) (the SPI, I2C and backlight pins, the PSRAM mode); the display itself is ESPHome's own [`mipi_rgb` model `GUITION-4848S040`](https://esphome.io/components/display/mipi_rgb/), which holds its pins and start-up commands |
| **Sunton ESP32-8048S043C** (capacitive) | 4.3", 800×480 | GT911 | [ESPHome device database](https://devices.esphome.io/devices/Sunton-ESP32-8048S043C) (every pin, the timings, the processor options); ESPHome's [`mipi_rgb` model `ESP32-8048S050`](https://esphome.io/components/display/mipi_rgb/), the 5-inch sibling, has the same display pins and timings |

| **ESP32-2432S028R** "cheap yellow display" (CYD), three versions | 2.8", 320×240: ILI9341 (one micro-USB port), ST7789 or ILI9342 (two USB ports) | XPT2046 (resistive) | ESPHome's own [`mipi_spi` models `ESP32-2432S028`, `-7789` and `-9342`](https://esphome.io/components/display/mipi_spi/) (the chip, its chip-select and data/command pins); the bus, backlight and touch pins from the board's [community pin reference](https://github.com/witnessmenow/ESP32-Cheap-Yellow-Display/blob/main/PINS.md); the touch calibration from ESPHome's [xpt2046 page](https://esphome.io/components/touchscreen/xpt2046/). The ESPHome device database has no page for it. |
| **LCDwiki ES3C28P** (capacitive; the ES3N28P is the same board without touch) | 2.8", 320×240, ILI9341V (IPS) | FT6336G | LCDwiki's [pin table](https://www.lcdwiki.com/2.8inch_ESP32-S3_Display) (every pin: the bus, the backlight, the touch chip's bus, interrupt and reset; read 2026-12-20); the display itself is ESPHome's own [`mipi_spi` model `ES3C28P`](https://esphome.io/components/display/mipi_spi/) (ESPHome 2026.12.0 and later), which holds LCDwiki's start-up commands, its chip-select and data/command pins and its inverted colors; the touch chip is ESPHome's [`ft63x6`](https://esphome.io/components/touchscreen/ft63x6/) |
| **M5Stack Tab5**, first revision | 5", 720×1280, ILI9881C (MIPI-DSI) | GT911 | [ESPHome device database](https://devices.esphome.io/devices/M5Stack-Tab5) (every pin: the ESP32-C6 Wi-Fi co-processor, the regulator, the IO expanders that hold the reset lines and the Wi-Fi power, the touch interrupt, the backlight); ESPHome's [`mipi_dsi` model `M5STACK-TAB5`](https://esphome.io/components/display/mipi_dsi/) |

The Guition and the Sunton are ESP32-S3 boards with 8 MB of PSRAM and 16 MB of
flash; the Tab5 is an ESP32-P4 with 16 MB of flash and PSRAM, and Wi-Fi from
the ESP32-C6 beside it; the ES3C28P is an ESP32-S3 with 8 MB of PSRAM and
16 MB of flash on a 320×240 panel, so it gets the CYD's compact layout without
the CYD's tight memory; the CYD is a plain ESP32 with 4 MB of flash and no
PSRAM. All are built with the ESP-IDF framework. The Guition's relay module,
the Tab5's battery, speaker, microphone and camera, the ES3C28P's speaker,
microphone, RGB LED, battery and card slot, and the CYD's RGB LED, light
sensor and speaker are not in the config.

**The CYD's three versions.** They share a name and their pins, but not the
display chip, so the admin lists each one: the micro-USB board has the
ILI9341; a board with two USB ports has the ST7789 or the ILI9342, and nothing
on the outside says which. If the picture is garbled or its colors are wrong,
install the config of the other one. The ILI9341 and ST7789 are portrait chips
turned to landscape in the chip itself; if the picture is upside down, flip
both `mirror_x` and `mirror_y` under the display's `transform`.

**The CYD's touch is resistive** and is calibrated board by board. The config
starts from the numbers on ESPHome's xpt2046 page and logs the raw reading of
every touch (`touch raw x=… y=…` in ESPHome's log): touch the four edges, put
the smallest and largest readings into `calibration`, and flip `mirror_x` or
`mirror_y` under the touchscreen's `transform` if a touch lands mirrored.

**The Tab5's revisions.** Only the first Tab5 (ILI9881C display, GT911 touch)
is here, because it is the only one the ESPHome device database has a config
for. ESPHome 2026.12.2 has display models for the later ones
(`M5STACK-TAB5-ST7123`, `M5STACK-TAB5-ST7121`) and an `st7123` touch driver,
but no primary source yet gives their touch chip's wiring (its address,
interrupt and reset lines) or says how to tell an ST7123 from an ST7121 from
the outside.

Not in this version, because we could not confirm their wiring from a primary
source (checked again 2026-12-13):

- **Other ESP32-P4 panels** (Guition JC1060P470, Waveshare ESP32-P4 86 panel
  and its WIFI6-Touch-LCD siblings). ESPHome 2026.12.2 has their displays
  (`mipi_dsi` models) and the `esp32_hosted` Wi-Fi co-processor, so nothing
  is missing in ESPHome itself; what is missing is a primary source for each
  board's other pins (the co-processor's SDIO and reset pins, the touch chip's
  bus, interrupt and reset, the backlight). The ESPHome device database has
  no page for any of them; the JC1060P470 also has a second revision (V2)
  with another panel.
- **The later M5Stack Tab5s** (ST7123 or ST7121 display), above.
- **In-wall 86-box panels** other than the Guition above.

A board is added by a definition in `backend/homeframe/esp/boards.py` with its
sources; the layout already sizes itself from the panel's width and height.

## What the screen shows

One fixed layout, so these screens are not in **Design** and there is no board
size to pick for them: the buttons come from the room's own wall board. The
screen's backlight is a setting of the device in Home Assistant, not one of
the room's lights, so **Lights** does not switch the screen off.

On a square or tall panel the clock is on top and the controls below; on a wide one the clock is on the left and the controls on the
right.

**On a 320×240 panel** (the CYD) the layout is the compact one: scaled down,
the big one would have 10-pixel text and 30-pixel buttons. The text stays at
16 pixels and every button at 48 pixels or more: the clock is a narrow column
on the left with the date and the weather under it (each may wrap to two
lines), the controls take the rest, and the thermostat row drops its name
and keeps **−**, the setpoint and **+**.

- **The time**, from the board's own clock (set from Home Assistant, or from
  the internet in a house without it), 12- or 24-hour as the house is.
- **The date, the weather and the alert of the moment**, which the screen asks
  this server for once a minute (`GET /api/esp/device/<id>/state`, with its key
  in an `X-Homeframe-Key` header). The weather is the room's board's; the alert
  is the worst one the room's walls are showing, in a red band (amber when it
  is not critical), scrolling if it is long.
- **The room's controls**, from what the room's board shows, in the board's
  order (a room without a board gets what a starter board would pick):
  - **Lights** and a brightness slider, for every light in the room at once;
  - up to six buttons: the room's lights one by one (three at most, when there
    is more than one), its scenes (three at most), and play/pause for the
    room's speaker;
  - the thermostat's setpoint, with **−** and **+**.

  A lit button means the light is on, as Home Assistant says it. Names longer
  than 24 characters are cut with "…", and so is one long word that does not
  fit its button (it is not broken in the middle).
- **The theme.** The screen wears its room's theme (or the house's): the
  background, the buttons, the text and the accent color, and the corners.
  A new theme reaches the screen within a minute.

### At night

The screen follows the room's night setting, the one the walls use (the
board's night entity, else the house's under **Design → Night**; a
house that has not said when it sleeps: 23:00 to 06:00).

| When | The backlight |
|---|---|
| By day, in use | 85% |
| By day, untouched for 30 seconds | 35% |
| At night, in use | 15% |
| At night, untouched for 30 seconds | off, until the next touch (which only wakes it) |

A critical alert turns it back on. The levels and the 30 seconds are in the
screen's **Settings**. A screen nobody has touched goes dark when night
begins, and comes back dimmed in the morning.

### Languages

The screen speaks the house's language, or the one chosen in the screen's
**Settings**: today English (US or UK) and Arabic, the languages Homeframe
ships (Chinese and Japanese words are in, machine-translated, below). Its own words (the date, the weather, **Lights**, the 12-hour clock's
marks, and "Light 1" for a light whose name it cannot draw) come from the
same words the e-ink displays use.

The fonts are bitmaps made when ESPHome builds the firmware, so the config
names every letter the screen may draw. Every alphabet is in every config, so a
new name or another language shows without a new install; Chinese, Japanese and
Korean have too many characters for that:

| Text | Font | What goes in |
|---|---|---|
| Latin, Greek, Cyrillic | Inter | the Latin core set, the Greek and Cyrillic letters |
| Arabic | Noto Sans Arabic | the whole alphabet in its joined forms (about 150 glyphs), twice: beside Inter's digits, and with Noto's own for an Arabic house's lines |
| Hebrew | Noto Sans Hebrew | the alphabet |
| Chinese, Japanese, Korean | Noto Sans SC, TC, JP or KR | only the characters the names, and the house's language, used when the config was written: a name with Hangul is drawn Korean, one with kana Japanese, the rest Chinese (Traditional in Taiwan, Hong Kong and Macau) |

A name that later needs a Chinese, Japanese or Korean character the firmware
has not got is said plainly ("Light 1"), and a screen switched to Chinese or
Japanese speaks English, until the config is installed again. The screen's row
in the admin says so.

Right-to-left text uses LVGL's own bidi and Arabic joining, which ESPHome
leaves off; the config turns them on (`build_flags`). In an Arabic house the page is mirrored: the clock on the right
of a wide panel, the lines aligned right, the buttons in right-to-left order.
A right-to-left name in an English house finds its own direction.

### Firmware size

The app and the static RAM, as ESPHome 2026.12.2 (ESP-IDF 6.1.1) reports them,
for a full room in English. Before is the config Homeframe wrote until
2027-01-02, with the room built in; now is the general page that takes the room
while it runs, with every alphabet:

| Board | App before | App now | Of | Static RAM before | Static RAM now | Of |
|---|---|---|---|---|---|---|
| Guition 4848S040 | 1,267,290 (15.6%) | 1,470,258 (18.1%) | 8,126,464 | 116,562 (34.1%) | 118,626 (34.7%) | 341,760 |
| Sunton 8048S043C | 1,241,451 (15.3%) | 1,473,271 (18.1%) | 8,126,464 | 115,355 (33.8%) | 117,451 (34.4%) | 341,760 |
| LCDwiki ES3C28P | 1,212,281 (14.9%) | 1,339,133 (16.5%) | 8,126,464 | 115,061 (33.7%) | 117,125 (34.3%) | 341,760 |
| CYD ILI9341 | 1,203,745 (65.6%) | 1,330,741 (72.5%) | 1,835,008 | 51,814 (28.7%) | 53,886 (29.8%) | 180,736 |
| CYD ST7789 | 1,203,733 (65.6%) | 1,330,729 (72.5%) | 1,835,008 | 51,814 (28.7%) | 53,886 (29.8%) | 180,736 |
| CYD ILI9342 | 1,203,761 (65.6%) | 1,330,757 (72.5%) | 1,835,008 | 51,814 (28.7%) | 53,886 (29.8%) | 180,736 |
| M5Stack Tab5 | 1,353,195 (16.7%) | 1,740,391 (21.4%) | 8,126,464 | 94,140 (14.4%) | 96,212 (14.7%) | 655,360 |

In bytes. The language no longer changes it: the CYD's Arabic house was
1,224,453 bytes (66.7%) and is 1,330,901 (72.5%). Rooms named in Chinese and
Japanese add about 14 KB (73.3%).

The CYD is the tight one: it has no PSRAM, so Wi-Fi, LVGL's draw buffer (a
quarter of the screen, 38 KB), the Home Assistant API, the HTTP requests and
the room's own data (at most 3.6 KB as text, somewhat more once read) share
what its static RAM leaves. It compiles and the numbers fit; whether it runs
smoothly with all of them at once is something only a real board can say.

**Changing a running screen was checked without a board** (2027-01-02): the
config was built by ESPHome for its `host` platform and drawn in an SDL window,
asking a demo house's server, with a small program standing in for Home
Assistant. A CYD (320×240) had its room, language (German, Swedish, three kinds
of Arabic, and Chinese, which falls back to English), brightness and rest time
changed while it ran, a room taken away, and buttons pressed through the
server; then the server was stopped: the buttons went straight to Home
Assistant, the screen was restarted and kept its page, and it picked the server
up again when it was back. The Guition (480×480) had its theme, language and
room changed, and showed an alert; the Sunton (800×480) and the Tab5 (720×1280)
their language and room. The backlight is a line in a log there, and memory,
Wi-Fi, flash and touch are a computer's, not a board's.


**How the layouts were checked without a board** (2026-12-23): every CYD layout (a full
room, one light, no lights, nothing, long names, no Home Assistant, Arabic,
Chinese, Japanese, mixed scripts) was drawn by ESPHome itself on a computer
(its `host` platform with an SDL window at 320×240, the same LVGL page,
fonts and scripts), as it comes and upside down. That, and the run above,
found and fixed six things:

- the clock and the thermostat's number were drawn in LVGL's dark default
  text color;
- Arabic sat about 6 pixels low and lost its feet. ESPHome places each
  glyph by its own font file's ascender, and Noto Sans Arabic's is much
  taller than Inter's. Arabic labels are now lifted by the difference, and
  in an Arabic house the digits and punctuation come from Noto Sans Arabic
  too, so a line of Arabic is one font's glyphs. A Latin name in an Arabic
  house keeps its place, but its digits sit a little low;
- a right-to-left line that LVGL wraps itself is drawn about a space
  further right than it measures it, so the first letter of the date and
  the weather was cut at the screen's edge. Those lines keep a space of
  padding on the right;
- a one-word name a little too wide for its button was broken mid-word;
- LVGL draws a panel in strips and leaves out a line whose font's height ends
  above the strip, so Arabic letters, which hang lower, lost their feet where a
  strip began. The config says those fonts are taller;
- a time in Western digits in a right-to-left house was drawn back to front
  (14:05 as 05:14). It starts with a left-to-right mark now.

A test runs ESPHome's own touch arithmetic on the
config: with the calibration from ESPHome's xpt2046 page, the calibration's
corners land on the screen's corners, the other way round when the screen
is mounted upside down. What it cannot say is whether your board's touch
matches those numbers (resistive panels differ; see above).

### Known limits of the screen's text

What the screen's graphics library (LVGL 9.6 in ESPHome 2026.12) cannot do,
what Homeframe does about it, and what stays out of reach:

- **Arabic-Indic digits**, drawn but not by LVGL's rules. LVGL's bidi takes
  them for Arabic letters and would print a number backwards, so Homeframe
  sends each number back to front and LVGL's reversal puts it right. A house
  that writes them (Egypt, Saudi Arabia and the other regions where Arabic
  uses ٠١٢٣, or a language setting with `-u-nu-arab`) gets them in the date,
  the weather, an alert and the clock (٢:٠٥ م), and on the buttons: the
  numbers in names written in Arabic ("إضاءة الرف ٢"), the numbers of a light
  or scene whose name cannot be drawn ("ضوء ١") and the thermostat's setpoint
  (٢١٫٥°, with the Arabic decimal sign); every config of an Arabic house
  carries their glyphs. A name written in Latin letters keeps its Western
  digits ("Office 2"). Persian digits become Western ones. In Arabic the
  weather says the high and the low in words ("العظمى ٧٥° الصغرى ٦٠°").
- **Full Arabic shaping.** LVGL swaps each letter for its joined form and
  makes the lam-alef ligature; it places no vowel marks, so the harakat,
  shadda, sukun, the dagger alef and the Quranic marks are stripped before
  the text reaches the screen (their presentation forms too), and the
  letters under them stay. Homeframe adds one ligature to the room's names
  before LVGL sees them: the word Allah as ﷲ (U+FDF2), as in "عبدالله".
  Other ligatures cannot be added the same way: LVGL's joining does not know
  the presentation-form ligatures (U+FC00 to U+FDFF), so the letters on
  either side of one would stop joining it. They would need LVGL's joining
  turned off and every text the server sends shaped on the server instead,
  which the screens in houses today would draw wrong. Persian letters join;
  letters outside LVGL's table (some Urdu ones) show unjoined.
- **Hebrew points** and cantillation are stripped the same way; a letter
  written with its point as one character (שׁ, U+FB2A) keeps its letter.
- **German as the house's language**: the words are in `eink/words.py`
  (`de`, machine-drafted, native review welcome), with dates as
  "Samstag, 31. Oktober" and the 24-hour clock. Its letters (ä, ö, ü, ß) are
  in the Latin glyph set every config already carries.
- **Chinese and Japanese as the house's language**: the words are in
  `eink/words.py` for Simplified Chinese (`zh`), Traditional Chinese (`zh-TW`,
  `zh-HK`, `zh-MO` or the Hant script) and Japanese (`ja`), with dates as
  10月31日 and the 12-hour clock mark first (下午2:05, 午後2:05). **These are
  machine translations** that no native speaker has read yet; corrections are
  welcome (docs/TRANSLATING.md, "Machine-translated languages"). The config
  carries the fixed characters of the house's language (days, 月 and 日, the
  weather, the screen's own labels: about 45 to 50 characters) in the house's
  Noto Sans, beside the names'. A house can choose them (the screens' catalogs
  for them are machine translations too); the e-ink faces keep
  saying English for them, because the e-ink renderer's fonts have no CJK
  glyphs. Korean has no words yet (names only). An alert whose words the
  screen's fonts do not hold shows as "Alert" (or "警报", "警告"), because only
  the room's names and the fixed words were known when the config was written.
- **Thai, the Indian scripts and others that need real shaping**, and
  emoji, are not supported, and cannot be with LVGL as ESPHome builds it:
  LVGL draws one glyph per character, in order, from ESPHome's bitmap
  fonts, and has no text shaper. Devanagari, Bengali, Tamil and the other Indian scripts
  reorder vowel signs and join consonants into conjuncts, and Thai, Lao and
  Khmer stack marks above and below a letter; Unicode has no
  presentation forms for them that could be sent ready-made, as Arabic's
  are. A name in them becomes "Light 1", "Scene 2" (in the house's own
  words and digits). The wall screens, phones and the apps draw them fine;
  only the small ESP32 touchscreens cannot.

## Add one

You need the [ESPHome add-on](help/esphome.md) (or `esphome` on a computer)
and a USB cable for the first install.

1. **Screens → Add a screen → Small touchscreen.** Type a name, pick the board
   and its room, and check the server address the screen will use.
2. Homeframe shows, **once**, two lines for ESPHome's `secrets.yaml` (the
   screen's key for this server, and its Home Assistant API key) and the
   config, which you can copy or download. It also says what will be on the
   screen. The secrets file also needs `wifi_ssid`, `wifi_password` and
   `homeframe_ota_password` (any password) if they are not there yet.
3. In ESPHome, make a new device, paste the config, and install it over USB.
4. Home Assistant finds the device. Add it, then open **Settings → Devices &
   services → ESPHome**, the device's **Configure**, and turn on **Allow the
   device to perform Home Assistant actions**. The buttons go through
   Homeframe and work without it, but when Homeframe does not answer the
   screen asks Home Assistant itself, and that needs this.

**New key** retires the old key: put the new line in ESPHome's secrets and
install the config again. Nothing on this page sends anything to a device.

### What changes by itself, and what takes an install

The config is the same whatever the room is: one page with a fixed set of
places (the clock, the date, the weather, the line for a game, the air or a
package, the alert, the Lights button and its slider, six buttons, the
thermostat's row). What goes in each place is data the screen gets from
Homeframe with its once-a-minute request, whenever it differs from what it
has. It keeps the last one in its flash, so it starts with the right room
when Homeframe is away.

| You change | Takes an install? |
|---|---|
| The room, or its board's lights, scenes, thermostat or speaker, and their order | No |
| A light's, scene's or room's name | No (but see Chinese, Japanese and Korean below) |
| The language, the 12- or 24-hour clock, right to left | No; **yes** for Chinese and Japanese, whose characters are in the config |
| The theme: colors and corners | No |
| The brightness in use, left alone and at night, and when it rests | No |
| A Sports tile, the air or Packages turned on or off | No |
| A name with Chinese, Japanese or Korean characters it does not have | **Yes**, to draw them |
| How it is mounted | **Yes**: the picture and the touch are turned by the display's and the touch chip's own set-up |
| Another board | **Yes**: remove the screen and add the new one |
| The screen's key, or the server's address | **Yes**: they are how it finds and proves itself to the server |
| Home Assistant added to the house, or removed | **Yes**: its connection is part of the firmware |
| The house's time zone | **Yes** |
| A new feature of the firmware itself | **Yes**, when the admin says a newer config has more |

The screen's row says when its config has to be installed again, and why. A
screen with a config from before this (Homeframe cannot send it anything new)
works exactly as it did, and its row says it **runs an older config**: every
change waits for an install, until it has had one.

**A light, speaker or thermostat it did not have before** shows at once and
can be switched at once, but Home Assistant is told which states to send only
as a device starts. So the screen restarts itself, once, for a few seconds,
when nobody is using it and it is not night; until then the new button does
not light up when the light is on.

### What a press does

A press goes to Homeframe (`POST /api/esp/device/<id>/press`, with the
screen's key), which checks it against the controls that screen has now, then
calls Home Assistant the way a wall's press is called. Anything else is
refused: another room's light, an action that is not for its kind. A screen
only ever gets lights, scenes, a speaker and a thermostat; locks, garage doors
and the alarm are not things it can have or ask for.

**When Homeframe does not answer**, the screen calls Home Assistant itself, as
the screens before this always did (that is what step 4 turns on). The nine
actions it can call are written in the config, each only on an entity of its
own kind. What it is sent is data: names, colors, numbers and entity ids, never
a lambda, YAML or an action, and it leaves out whatever it does not know.

### Mounted upside down

A screen's **Settings** also has **Mounted**: the usual way up, or upside down
(for a case where the connector ends up at the top). Upside down writes
`rotation: 180` under `lvgl:` (ESPHome's own option, which also rotates the
picture on the board's display driver) and flips `mirror_x` and `mirror_y` in
the touchscreen's transform, keeping the board's `swap_xy`, so a touch lands
under the finger. This was worked out on a real 4848S040 (#286); on the other
boards the config compiles but the touch is unproven. Quarter turns are not
offered: they change the layout's size and the touch for them is not proven.

### Without Home Assistant

The screen's buttons are Home Assistant's lights, scenes and thermostats, so in
a house without it the screen has none: it shows the time, the date, the
weather and the alert of the moment, larger. The admin says this before you
add one, and the config has no `api:` block.

## Health

The screen checks in once a minute, so it is listed with the other screens
under **Screens** and on Home:

- **Setting up** until its first check-in;
- **Working** while it checks in;
- **Needs attention** when its Wi-Fi is weak (−80 dBm or worse);
- **Offline** after five minutes of silence.

Under it, the row says when the config has to be installed again.

Its row shows its Wi-Fi signal and its ESPHome version. Its key is checked the
way every device key is: only a hash is stored, and it never travels in an
address.

## For developers

`backend/homeframe/esp/`: `boards.py` (the hardware definitions and their
sources), `spec.py` (what a screen is made from, a `Spec`), `layout.py` (every
size in pixels, and how a name fits its button), `slots.py` (the document of
what goes in the places, and what the firmware says it was built with),
`config.py` (the config, a function of a `Spec`), `controls.py` (the room's controls from its board), `state.py` (the
once-a-minute answer, from the same `gather` the e-ink faces use), `models.py`
and `store.py` (records in the `esp_screens` collection, `kind: "esp"`),
`samples.py` (the made-up rooms). The routes are `api/esp_screens.py`.

**The document** (`slots.py` `document`) is JSON with a shape number (`v`), a
revision (`rev`), the room, the clock, the colors, the backlight and the
entities. The screen names its config in `X-Homeframe-Config` and its
document's revision in `X-Homeframe-Slots`; the state answer has `slots` only
when the first is there and the second is not the current one, so a config from
before is answered as it always was. At most 3,680 bytes are sent (it has 3,840
bytes in flash, 16 pieces of 240). Everything in it has a default on the screen,
and a part it does not know is left alone, so **adding** to it needs nothing;
raise `SLOTS_VERSION` only if an older firmware would do the wrong thing with
it, and `CONFIG_VERSION` when `config.py` gains something worth an install (the
admin then offers it).

Check the configs with ESPHome's own checker (docker, python3 and the network):

```sh
scripts/esphome-check.sh                                  # esphome config, every sample
scripts/esphome-check.sh --compile full-guition-4848s040  # and build one (several GB, many minutes)
scripts/esphome-check.sh --keep /tmp/samples              # leave the configs to read
```

It runs ESPHome's container at the version in `boards.py` (`ESPHOME_VERSION`).
When ESPHome changes its LVGL or display schema, raise that version, run the
check, and fix what it names. CI runs the same script (step `esphome-config`)
when anything under `backend/homeframe/esp/` or the script changes.
