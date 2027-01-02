# Small ESP32 touchscreens

A cheap ESP32 touchscreen on the wall as a room remote: the time, the date, the weather, the alert of the moment, and buttons for the room's lights, scenes, thermostat and speaker. It is in beta: ESPHome's own checker and compiler accept the configuration for every board, and one owner has reported an earlier version working on the Guition. If you try it, please tell us how it went.

## Which boards

- **Guition ESP32-S3-4848S040** (4 inches, 480×480).
- **Sunton ESP32-8048S043C** (4.3 inches, 800×480, the capacitive one).
- **ESP32-2432S028R**, the "cheap yellow display" (2.8 inches, 320×240, resistive touch), in its three versions: one micro-USB port (ILI9341), or two USB ports (ST7789 or ILI9342: if the picture or its colors are wrong, pick the other). It gets a compact layout. If a touch lands in the wrong place, the configuration says how to calibrate it.
- **LCDwiki ES3C28P** (2.8 inches, 320×240, capacitive touch). The same compact layout.
- **M5Stack Tab5** (5 inches, 720×1280, ESP32-P4), the first revision only (ILI9881C display).

Other boards are not offered until their wiring can be confirmed.

## What to set up, and where

1. Screens → Add a screen → **Small touchscreen**. Type a name, pick the board and its room.
2. Homeframe shows two lines for ESPHome's secrets and the configuration. Copy or download them.
3. In the [ESPHome](esphome.md) add-on, make a new device, paste the configuration, and install it over USB.
4. In Home Assistant, add the device when it is found, then open Settings → Devices & services → ESPHome, the device's **Configure**, and turn on **Allow the device to perform Home Assistant actions**. The screen needs it to work its buttons when Homeframe itself is not running.

## After you change something

You install the configuration once. After that the screen asks Homeframe every minute, and takes these by itself:

- its room, and the room's lights, scenes, thermostat and speaker, in the order the room's board shows them;
- their names, and the screen's language and clock;
- the theme's colors;
- its brightness and how soon it rests: open the screen's **Settings** under Screens → **Small touchscreens**;
- the line under the weather for your teams' game (see [Sports scores](sports.md)), the air or a package.

When a new light, speaker or thermostat is among them, the screen restarts itself for a few seconds, once, while nobody is using it.

These still need the configuration downloaded and installed again from ESPHome, and the screen's row says so when it is due:

- how it is mounted (the usual way up, or upside down);
- Chinese or Japanese as its language, and names with Chinese, Japanese or Korean characters it does not have yet. Until then it says "Light 1" for such a name, and speaks English;
- a new key, another server address, another time zone, or Home Assistant added to the house or removed.

**A screen you installed before this was possible** keeps working as it did. Its row says it runs an older configuration: install it once more, and later changes reach it by themselves.

## Common problems

- **The buttons do nothing**: Homeframe is not running, and "Allow the device to perform Home Assistant actions" is off (step 4). Or the screen was removed from Homeframe or given a new key: the one it has no longer works. On an older configuration every press needs that setting.
- **A new button works but does not light up**: the screen has not restarted yet. It does when nobody has touched it for a while, by day.
- **No buttons at all**: the house has no Home Assistant, or the room has no lights, scenes, thermostat or speaker on its board.
- **A name reads "Light 1"**: the screen draws Latin, Greek, Cyrillic, Arabic, Hebrew, Chinese, Japanese and Korean letters, but not scripts that need more shaping (Thai, the Indian scripts) or emoji. See [Languages](../ESP32-SCREENS.md#languages).
- **A renamed light shows its old name**: give it a minute. If its row says it runs an older configuration, install it again.
- **"Setting up" for a long time**: the screen has not reached Homeframe yet. Check the server address in the configuration and the board's Wi-Fi.
