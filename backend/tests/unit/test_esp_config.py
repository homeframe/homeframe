"""The ESPHome config Homeframe writes for a small ESP32 touchscreen (#58).

ESPHome's own checker reads the same sample rooms in CI (scripts/esphome-check.sh);
these hold what a checker cannot know: that the config is the same whatever the
room is, that the document it carries (esp/slots.py, #398) has the room's
controls, that the rows fit the panel, and what a name the fonts cannot draw
becomes.
"""

from __future__ import annotations

import json
import re

import pytest
import yaml

from homeframe.esp import slots
from homeframe.esp.boards import BOARDS, ESPHOME_VERSION
from homeframe.esp.config import (
    MAX_LABEL,
    Climate,
    Controls,
    Light,
    Media,
    Palette,
    Scene,
    Spec,
    config_yaml,
    device_name,
    fitted,
    label,
    layout_for,
    needs,
    screen_text,
    secret_name,
    secrets_lines,
    tiles_of,
    valid_server,
)
from homeframe.esp.layout import _text_width
from homeframe.esp.samples import ARABIC_WORDS, CASES, CHINESE, FULL, LONG, ZH_WORDS, samples


class _Tagged(str):
    pass


class Loader(yaml.SafeLoader):
    """ESPHome's own tags (`!secret`, `!lambda`), kept as tagged strings."""


def _tag(tag: str):
    def construct(loader, node):
        value = _Tagged(loader.construct_scalar(node))
        value.tag = tag  # type: ignore[attr-defined]
        return value

    return construct


for _name in ("!secret", "!lambda"):
    Loader.add_constructor(_name, _tag(_name))


def load(spec: Spec) -> dict:
    return yaml.load(config_yaml(spec), Loader=Loader)  # noqa: S506 - a SafeLoader subclass


def spec(controls: Controls = FULL, model: str = "guition_4848s040", **over) -> Spec:
    return Spec(**{"id": "kitchen-remote", "name": "Kitchen remote", "model": model,
                   "server": "http://192.0.2.10:8080", "room": "Kitchen",
                   "controls": controls, **over})


def widgets(node, kind: str | None = None) -> list[dict]:
    """Every widget under `node`, as (kind, config) flattened; or those of one kind."""
    out = []
    for item in node.get("widgets") or []:
        for name, config in item.items():
            out.append({"kind": name, **config})
            out += widgets(config)
    return [w for w in out if kind is None or w["kind"] == kind]


def page(config: dict) -> dict:
    return config["lvgl"]["pages"][0]


def doc(spec: Spec) -> dict:
    """What goes in the screen's places."""
    return slots.document(slots.drawn(spec))


def carried(spec: Spec) -> dict:
    """The document the config brings, as the firmware reads it."""
    load_slots = next(s for s in load(spec)["script"] if s["id"] == "load_slots")
    return json.loads(re.search(r'R"HF\((.*)\)HF"', load_slots["then"][0]["lambda"]).group(1))


def texts(document: dict) -> list[str]:
    """Every name in a document."""
    return [document["room"], *(x["text"] for x in (
        document.get("lights"), document.get("climate"), *document.get("tiles", []))
        if x and "text" in x)]


def ids(config: dict) -> set[str]:
    return {w["id"] for w in widgets(page(config)) if "id" in w}


def actions(config: dict) -> list[dict]:
    """Every Home Assistant action the config has."""
    found = []

    def walk(node) -> None:
        if isinstance(node, dict):
            if "homeassistant.action" in node:
                found.append(node["homeassistant.action"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk([config["script"], page(config)])
    return found


# --- every sample is YAML with the same skeleton --------------------------------------


@pytest.mark.parametrize("name", sorted(samples()))
def test_every_sample_is_valid_yaml_with_the_right_shape(name: str) -> None:
    sample = samples()[name]
    config = load(sample)
    board = BOARDS[sample.model]
    assert config["esphome"]["name"] == "${name}"
    assert config["substitutions"]["name"] == device_name(sample.id)
    assert config["substitutions"]["homeframe_url"] == "http://192.0.2.10:8080"
    assert config["esp32"]["framework"]["type"] == "esp-idf"
    # The CYD is a plain ESP32 without PSRAM; the others have it.
    assert config.get("psram", {}).get("mode") == {
        "esp32s3": "octal", "esp32p4": "hex"}.get(config["esp32"]["variant"])
    assert config["display"][0]["id"] == "panel"
    assert config["touchscreen"][0]["platform"] == (
        "xpt2046" if sample.model.startswith("cyd_")
        else "ft63x6" if sample.model == "lcdwiki_es3c28p" else "gt911")
    assert config["touchscreen"][0]["on_release"] == [{"script.execute": "screen_wake"}]
    assert config["light"][0]["id"] == "display_backlight"
    assert config["lvgl"]["displays"] == ["panel"]
    # The state it asks the server for, with its key as a secret, never in the address.
    poll = next(s for s in config["script"] if s["id"] == "fetch_state")
    get = poll["then"][0]["if"]["then"][0]["http_request.get"]
    assert get["url"] == "${homeframe_url}/api/esp/device/${screen_id}/state"
    key = get["request_headers"]["X-Homeframe-Key"]
    assert key.tag == "!secret" and str(key) == secret_name(sample.id)
    assert config["interval"][0]["interval"] == "60s"
    # The clock, the date, the weather and the alert are on every screen.
    assert {"clock_label", "date_label", "weather_label", "alert_box", "alert_label"} <= ids(config)
    # What it says it was built with, and which document it has.
    assert get["request_headers"]["X-Homeframe-Config"] == "${config_tag}"
    assert 'id(slots)["rev"]' in get["request_headers"]["X-Homeframe-Slots"]
    assert config["substitutions"]["config_tag"] == slots.config_tag(slots.drawn(sample))
    # The document it brings is read back as it was written, and fits its place in flash.
    assert carried(sample) == doc(sample)
    assert slots.size_of(doc(sample)) <= slots.MAX_BYTES < get["max_response_buffer_size"]
    # Nothing is wider or taller than the panel.
    for widget in widgets(page(config)):
        assert widget.get("width", 0) <= board.width, widget
        assert widget.get("height", 0) <= board.height, widget


def test_the_guition_uses_esphomes_own_model_and_the_device_pages_pins() -> None:
    config = load(spec())
    assert config["esp32"] == {"variant": "esp32s3", "flash_size": "16MB",
                               "framework": {"type": "esp-idf"}}
    panel = config["display"][0]
    assert (panel["platform"], panel["model"]) == ("mipi_rgb", "GUITION-4848S040")
    assert config["spi"] == [{"id": "lcd_spi", "clk_pin": "GPIO48", "mosi_pin": "GPIO47"}]
    assert config["i2c"][0]["sda"] == "GPIO19"
    assert config["i2c"][0]["scl"] == {"number": "GPIO45", "ignore_strapping_warning": True}
    assert config["output"][0]["pin"] == "GPIO38"


def test_the_sunton_has_the_device_pages_pins_and_timings() -> None:
    config = load(spec(model="sunton_8048s043c"))
    panel = config["display"][0]
    assert panel["dimensions"] == {"width": 800, "height": 480}
    assert (panel["de_pin"], panel["hsync_pin"], panel["vsync_pin"], panel["pclk_pin"]) == (
        "GPIO40", "GPIO39", "GPIO41", "GPIO42")
    assert panel["data_pins"]["red"] == ["GPIO45", "GPIO48", "GPIO47", "GPIO21", "GPIO14"]
    assert panel["data_pins"]["green"] == ["GPIO5", "GPIO6", "GPIO7", "GPIO15", "GPIO16", "GPIO4"]
    assert panel["data_pins"]["blue"] == ["GPIO8", "GPIO3", "GPIO46", "GPIO9", "GPIO1"]
    assert (config["i2c"][0]["sda"], config["i2c"][0]["scl"]) == ("GPIO19", "GPIO20")
    assert config["output"][0]["pin"] == "GPIO2"


@pytest.mark.parametrize(("board", "model", "turned"), [
    ("cyd_2432s028r", "ESP32-2432S028", {"swap_xy": True, "mirror_x": False, "mirror_y": False}),
    ("cyd_2432s028r_st7789", "ESP32-2432S028-7789",
     {"swap_xy": True, "mirror_x": True, "mirror_y": False}),
    ("cyd_2432s028r_ili9342", "ESP32-2432S028-9342", None),
])
def test_the_cyd_has_the_reference_pins_and_esphomes_model(board, model, turned) -> None:
    config = load(spec(model=board))
    assert config["esp32"] == {"variant": "esp32", "flash_size": "4MB",
                               "framework": {"type": "esp-idf"}}
    assert "psram" not in config
    panel = config["display"][0]
    assert (panel["platform"], panel["model"], panel["spi_id"]) == ("mipi_spi", model, "lcd_spi")
    assert panel.get("transform") == turned
    if turned:
        assert panel["dimensions"] == {"width": 320, "height": 240}
    lcd, touch_bus = config["spi"]
    assert (lcd["clk_pin"], lcd["mosi_pin"], lcd["miso_pin"]["number"]) == (
        "GPIO14", "GPIO13", "GPIO12")
    assert (touch_bus["clk_pin"], touch_bus["mosi_pin"], touch_bus["miso_pin"]) == (
        "GPIO25", "GPIO32", "GPIO39")
    touch = config["touchscreen"][0]
    assert (touch["spi_id"], touch["cs_pin"], touch["interrupt_pin"]) == (
        "touch_spi", "GPIO33", "GPIO36")
    assert set(touch["calibration"]) == {"x_min", "x_max", "y_min", "y_max"}
    assert config["output"][0]["pin"] == "GPIO21"


def test_the_es3c28p_has_lcdwikis_pins_and_esphomes_model() -> None:
    config = load(spec(model="lcdwiki_es3c28p"))
    assert config["esp32"]["variant"] == "esp32s3"
    assert config["esp32"]["flash_size"] == "16MB"
    assert config["psram"] == {"mode": "octal", "speed": "80MHz"}
    panel = config["display"][0]
    assert (panel["platform"], panel["model"], panel["spi_id"]) == (
        "mipi_spi", "ES3C28P", "lcd_spi")
    assert panel["dimensions"] == {"width": 320, "height": 240}
    # Measured on a real board, USB-C on the left.
    assert panel["transform"] == {"swap_xy": True, "mirror_x": True, "mirror_y": False}
    (lcd,) = config["spi"]
    assert (lcd["clk_pin"], lcd["mosi_pin"], lcd["miso_pin"]) == ("GPIO12", "GPIO11", "GPIO13")
    assert (config["i2c"][0]["sda"], config["i2c"][0]["scl"]) == ("GPIO16", "GPIO15")
    touch = config["touchscreen"][0]
    assert (touch["platform"], touch["i2c_id"]) == ("ft63x6", "touch_bus")
    assert (touch["interrupt_pin"], touch["reset_pin"]) == ("GPIO17", "GPIO18")
    assert "calibration" not in touch
    assert touch["transform"] == {"swap_xy": True, "mirror_x": False, "mirror_y": True}
    assert config["output"][0]["pin"]["number"] == "GPIO45"


def test_the_es3c28p_gets_the_compact_layout() -> None:
    assert _climate_row(load(spec(model="lcdwiki_es3c28p"))) == ["button", "label", "button"]


def test_the_tab5_is_the_device_pages_first_revision() -> None:
    config = load(spec(model="m5stack_tab5"))
    assert config["esp32"]["variant"] == "esp32p4"
    assert config["psram"] == {"mode": "hex", "speed": "200MHz"}
    hosted = config["esp32_hosted"]
    assert (hosted["variant"], hosted["reset_pin"], hosted["clk_pin"], hosted["cmd_pin"]) == (
        "esp32c6", "GPIO15", "GPIO12", "GPIO13")
    assert [hosted[f"d{i}_pin"] for i in range(4)] == ["GPIO11", "GPIO10", "GPIO9", "GPIO8"]
    assert config["esp_ldo"] == [{"voltage": "2.5V", "channel": 3}]
    panel = config["display"][0]
    assert (panel["platform"], panel["model"]) == ("mipi_dsi", "M5STACK-TAB5")
    assert panel["reset_pin"] == {"pi4ioe5v6408": "pi4ioe1", "number": 4}
    assert (config["i2c"][0]["sda"], config["i2c"][0]["scl"]) == ("GPIO31", "GPIO32")
    touch = config["touchscreen"][0]
    assert (touch["platform"], touch["interrupt_pin"]) == ("gt911", "GPIO23")
    # The Wi-Fi chip's power stays on.
    power = config["switch"][0]
    assert (power["id"], power["restore_mode"], power["pin"]["number"]) == (
        "wifi_power", "ALWAYS_ON", 0)
    assert config["output"][0]["pin"] == "GPIO22"


def _climate_row(config: dict) -> list[str]:
    """The kinds of the thermostat row's widgets, in order."""
    for widget in widgets(page(config)):
        children = [next(iter(c.items())) for c in widget.get("widgets") or []]
        if any(child.get("id") == "climate_label" for _kind, child in children):
            return [kind for kind, _child in children]
    raise AssertionError("no thermostat row")


def test_the_small_layout_keeps_text_and_buttons_usable() -> None:
    lay = layout_for(320, 240, controls=True)
    assert lay.landscape and lay.lines == 2 and lay.body_font == 16
    # The thermostat's name has no room beside its buttons there; the setpoint takes it.
    assert _climate_row(load(spec(model="cyd_2432s028r"))) == ["button", "label", "button"]
    assert _climate_row(load(spec())) == ["label", "button", "label", "button"]


def test_every_board_names_where_its_pins_came_from() -> None:
    for board in BOARDS.values():
        assert board.sources and all(s.url.startswith("https://") for s in board.sources)
    assert ESPHOME_VERSION.count(".") == 2


# --- the room's controls ----------------------------------------------------------------


def test_a_full_room_has_its_lights_scenes_thermostat_and_play_pause() -> None:
    got = doc(spec())
    # The Lights button and the slider act on every light in the room, not three.
    assert got["lights"]["ids"] == [light.entity for light in FULL.lights]
    # Six tiles at most: three lights, play/pause, and the scenes that still fit.
    lights, scenes, media = tiles_of(FULL)
    assert (len(lights), len(scenes), media is not None) == (3, 2, True)
    assert [(t["kind"], t["id"]) for t in got["tiles"]] == [
        *(("light", x.entity) for x in lights), *(("scene", x.entity) for x in scenes),
        ("media", "media_player.living_room")]
    assert got["climate"]["id"] == "climate.living_room"


def test_the_firmware_is_the_same_whatever_the_room_is() -> None:
    """What makes a change need no install (#398): another room, language,
    theme, brightness and rest time change the document and nothing else."""
    def built(one: Spec) -> str:
        text = config_yaml(one)
        rev = doc(one)["rev"]
        return re.sub(r'R"HF\(.*\)HF"', "", text).replace(rev, "")

    plain = built(spec(Controls()))
    for other in (spec(), spec(LONG, hour12=False), spec(words=ARABIC_WORDS, room="المجلس"),
                  spec(sports=True, brightness=(60, 10, 5), idle_seconds=120),
                  spec(palette=Palette(bg=0xF6F3EC, radius=4))):
        assert built(other) == plain
    # These are the config's own: how it is mounted, Home Assistant, the zone,
    # and the Chinese, Japanese and Korean characters.
    for other in (spec(rotation=180), spec(home_assistant=False), spec(timezone="Asia/Tokyo"),
                  spec(CHINESE, words=ZH_WORDS)):
        assert built(other) != plain
        assert slots.config_tag(slots.drawn(other)) != slots.config_tag(slots.drawn(spec()))


def test_the_states_follow_what_the_document_names() -> None:
    config = load(spec())
    assert config["api"]["encryption"]["key"].tag == "!secret"
    assert config["time"][0]["platform"] == "homeassistant"
    assert [t["id"] for t in config["text_sensor"]] == [
        "ha_light_0", "ha_light_1", "ha_light_2", "ha_light_3", "ha_media"]
    # Nothing of the room is compiled: a stand-in Home Assistant has nothing for.
    assert {t["entity_id"] for t in config["text_sensor"]} == {"sensor.homeframe_not_used"}
    first, second = config["esphome"]["on_boot"]
    # Before the API starts (200), which is when Home Assistant is told what to send.
    assert first == {"priority": 600, "then": [{"script.execute": "load_slots"}]}
    assert second["priority"] < 0
    text = next(s for s in config["script"] if s["id"] == "load_slots")["then"][0]["lambda"]
    assert text.count("set_entity_id") == 2 * 4 + 2


def test_the_only_things_a_screen_can_call_are_written_in_it() -> None:
    """The server sends data: which action a press is, and on what kind of
    thing, is the firmware's own, and a lock, a door or an alarm is no kind."""
    config = load(spec())
    assert [a["action"] for a in actions(config)] == [
        "light.turn_on", "light.turn_off", "light.toggle", "light.turn_on", "scene.turn_on",
        "media_player.media_play", "media_player.media_pause", "media_player.media_play_pause",
        "climate.set_temperature"]
    # Each on an entity of its own kind only, whatever it was sent.
    for step in next(s for s in config["script"] if s["id"] == "call_home")["then"]:
        (action,) = step["if"]["then"]
        domain = action["homeassistant.action"]["action"].split(".")[0]
        assert f'what.rfind("{domain}.", 0) == 0' in step["if"]["condition"]["lambda"]
    for word in ("lock.", "cover.", "alarm_control_panel."):
        assert word not in config_yaml(spec())


def test_a_press_goes_to_the_server_and_home_assistant_is_the_fallback() -> None:
    scripts = {s["id"]: s for s in load(spec())["script"]}
    sent = scripts["send_press"]["then"][0]["if"]
    post = sent["then"][0]["http_request.post"]
    assert post["url"] == "${homeframe_url}/api/esp/device/${screen_id}/press"
    assert post["request_headers"]["X-Homeframe-Key"].tag == "!secret"
    # ESPHome names no type for a JSON body, and the server reads none without one.
    assert post["request_headers"]["Content-Type"] == "application/json"
    home = post["on_response"]["then"][0]["if"]
    # Refused is refused: only a server that is away is gone around.
    assert home["condition"]["lambda"] == (
        "return response->status_code == 404 || response->status_code >= 500;")
    assert home["then"][0]["script.execute"]["id"] == "call_home"
    assert post["on_error"]["then"][1]["script.execute"]["id"] == "call_home"
    assert sent["else"][0]["script.execute"]["id"] == "call_home"


def test_one_light_is_the_lights_button_alone() -> None:
    got = doc(spec(Controls(lights=(Light("light.hall", "Hall"),))))
    assert got["lights"]["ids"] == ["light.hall"] and "tiles" not in got and "climate" not in got


def test_a_room_with_no_lights_has_no_lights_row() -> None:
    _room, controls, _ha, _h12 = CASES["no-lights"]
    got = doc(spec(controls))
    assert "lights" not in got
    assert {"scene", "media"} == {t["kind"] for t in got["tiles"]}


def test_a_room_with_nothing_is_a_clock() -> None:
    got = doc(spec(Controls()))
    assert not {"lights", "tiles", "climate"} & set(got)
    # The clock has the screen to itself, and is larger for it; both are there.
    fonts = {f["id"]: f["size"] for f in load(spec())["font"]}
    assert fonts["font_clock_big"] > fonts["font_clock"]


def test_a_house_without_home_assistant_gets_no_api_and_no_buttons() -> None:
    config = load(spec(home_assistant=False))
    assert "api" not in config and "text_sensor" not in config
    assert actions(config) == [] and not widgets(page(config), "button")
    assert not {"send_press", "call_home", "tap"} & {s["id"] for s in config["script"]}
    assert config["time"][0]["platform"] == "sntp"
    assert [s["platform"] for s in config["sensor"]] == ["wifi_signal"]
    assert "no Home Assistant" in config_yaml(spec(home_assistant=False))
    assert "lights" not in doc(spec(home_assistant=False))


def test_the_thermostat_steps_within_its_range() -> None:
    controls = Controls(climate=Climate("climate.den", "Heat", step=1, low=45, high=95))
    climate = doc(spec(controls))["climate"]
    assert (climate["step"], climate["low"], climate["high"], climate["digits"]) == (1, 45, 95, 0)
    assert doc(spec())["climate"]["digits"] == 1
    step = next(s for s in load(spec())["script"] if s["id"] == "climate_step")
    lambda_ = step["then"][0]["if"]["then"][0]["lambda"]
    assert 'std::min(how["high"]' in lambda_ and 'std::max(how["low"]' in lambda_


def test_the_clock_is_12_or_24_hour_as_the_house_is() -> None:
    assert doc(spec(hour12=True))["clock"] == {
        "h12": True, "am": "AM", "pm": "PM", "gap": " ", "first": False}
    assert doc(spec(hour12=False))["clock"] == {"h12": False}
    assert load(spec(timezone="America/Chicago"))["time"][0]["timezone"] == "America/Chicago"
    assert "timezone" not in load(spec(timezone="x; rm"))["time"][0]


def test_night_dims_and_darkens_and_a_touch_wakes() -> None:
    got = doc(spec(brightness=(70, 20, 5), idle_seconds=90))
    assert got["light"] == [70, 20, 5] and got["idle"] == 90
    config = load(spec())
    scripts = {s["id"]: s for s in config["script"]}
    level, change = scripts["backlight"]["then"]
    # In use, or something critical: day or night. Left alone: dim by day, dark at night.
    assert "(id(night) ? (light[2] | 15) : (light[0] | 85))" in level["lambda"]
    assert "(id(night) ? 0 : (light[1] | 35))" in level["lambda"]
    assert "!id(resting) || (id(alert_critical)" in level["lambda"]
    dark = change["if"]["then"][0]["if"]
    assert dark["then"] == [{"light.turn_off": "display_backlight"}, {"lvgl.pause": None}]
    assert "lvgl.is_paused" in dark["else"][0]["if"]["condition"]
    assert "id(resting) = false;" in scripts["screen_wake"]["then"][0]["lambda"]
    assert "id(resting) = true;" in scripts["screen_rest"]["then"][0]["lambda"]
    assert config["lvgl"]["on_idle"][0]["timeout"] == "return id(idle_ms);"


def test_it_restarts_only_while_nobody_uses_it() -> None:
    scripts = {s["id"]: s for s in load(spec())["script"]}
    restart = scripts["restart_if_idle"]["then"][0]["lambda"]
    for needed in ("id(restart_wanted)", "id(resting)", "!id(night)", "millis() > 120000"):
        assert needed in restart
    keep = next(s for s in scripts["fetch_state"]["then"][0]["if"]["then"][0][
        "http_request.get"]["on_response"]["then"] if "slots_new" in str(s.get("if")))
    # Only when the document is in flash, to start with.
    assert "id(restart_wanted) = kept && !all;" in str(keep["if"]["then"][1]["lambda"])


def test_the_theme_is_the_screens_colors() -> None:
    got = doc(spec(palette=Palette(bg=0xF6F3EC, accent=0x2F6F4F, radius=4)))
    assert got["colors"][0] == 0xF6F3EC and got["colors"][4] == 0x2F6F4F and got["radius"] == 4
    assert len(got["colors"]) == 9


def test_the_revision_changes_with_anything_in_it() -> None:
    assert doc(spec())["rev"] == doc(spec())["rev"]
    changed = {doc(one)["rev"] for one in (
        spec(), spec(room="Den"), spec(hour12=False), spec(idle_seconds=60),
        spec(Controls()), spec(sports=True))}
    assert len(changed) == 6


# --- names -------------------------------------------------------------------------------


def test_long_names_are_cut_and_every_alphabet_is_there() -> None:
    got = texts(doc(spec(LONG)))
    cut = label(LONG.lights[0].label, "Light 1")
    assert len(cut) == MAX_LABEL and cut.endswith("…")
    assert "Крепкий кофе и работа" in got and "Θερμοστάτης" in got
    # An English room's fonts have them too, so a new name needs no install.
    body = next(f for f in load(spec())["font"] if f["id"] == "font_body")
    assert set("КрепийофработаΘερμοστάτης") <= set(body["glyphs"])


def _tile_label(document: dict, text: str) -> dict:
    places = [document.get("lights"), *document.get("tiles", [])]
    return next(x for x in places if x and x.get("text") == text)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_a_name_that_wraps_is_cut_after_two_lines(board: str) -> None:
    # Reported on a Guition (#286): three lines, the first and last cut in half.
    long = Controls(lights=(Light("light.a", "BBL X2D Chamber light"), Light("light.b", "Lamp")))
    got = doc(spec(long, model=board))
    size = BOARDS[board]
    lay = layout_for(size.width, size.height, controls=True)
    inner = lay.tile_w - 2 * lay.gap
    wrapped = _tile_label(got, fitted("BBL X2D Chamber light", inner, lay.body_font, 2))
    assert wrapped["lines"] == 2 and 2 * lay.line_h <= lay.row_h
    # A short one keeps its own height, so it stays in the middle of the button.
    assert "lines" not in _tile_label(got, "Lamp")
    assert "lines" not in _tile_label(got, "Lights")
    for widget in widgets(page(load(spec(long, model=board))), "label"):
        if str(widget.get("id", "")).startswith("tile_label"):
            assert widget["long_mode"] == "DOT"


def test_one_word_that_nearly_fits_is_cut_not_broken() -> None:
    # Rendered headless on a CYD's 320x240 (#270): "Ceiling" came out as
    # "Ceilin" over "g". One line high, LVGL's DOT cuts it: "Ceil…".
    got = doc(spec(model="cyd_2432s028r"))
    assert _tile_label(got, "Ceiling")["lines"] == 1
    assert "lines" not in _tile_label(got, "Lamp")


def test_the_backlight_is_a_setting_not_one_of_the_rooms_lights() -> None:
    for board in BOARDS:
        assert load(spec(model=board))["light"][0]["entity_category"] == "config", board


def test_text_the_screen_cannot_draw() -> None:
    assert screen_text("  Reading   lamp ") == "Reading lamp"
    assert screen_text("Café “Zoë” – 21°") == "Café “Zoë” – 21°"
    # Arabic, Hebrew and CJK names are drawn now (#270); Thai needs shaping LVGL lacks.
    assert screen_text("مصباح القراءة") == "مصباح القراءة"
    assert screen_text("客厅灯") == "客厅灯"
    assert screen_text("ไฟห้องนั่งเล่น") == ""
    assert label("ไฟห้องนั่งเล่น", "Light 1") == "Light 1"
    # Mostly readable keeps what is readable; an emoji is dropped.
    assert screen_text("Lamp 💡") == "Lamp"
    # ESPHome reads $name in a config as a substitution.
    assert "$" not in screen_text("Costs $5 ${name}")
    assert screen_text("x" * 50, 10) == "x" * 9 + "…"


def test_names_cannot_break_the_yaml() -> None:
    hostile = Controls(
        lights=(Light("light.a", 'Lamp" : [oops]'), Light("light.b", "it's: #1 {x}")),
        scenes=(Scene("scene.a", "- !lambda return 1;"),),
        media=Media("media_player.a", "Speaker"),
    )
    one = spec(hostile, name='Den "remote": yes', room="Den # 2")
    got = texts(carried(one))
    assert 'Lamp" : [oops]' in got and "it's: #1 {x}" in got and "- !lambda return 1;" in got
    assert got[0] == "Den # 2"
    assert load(one)["substitutions"]["friendly_name"] == 'Den "remote": yes'


def test_a_name_is_never_read_as_code() -> None:
    """ESPHome reads `id(x)`, `${x}` and `//` in a lambda's text: a name with
    one arrives as JSON's own escapes, and reads the same on the screen."""
    names = Controls(lights=(Light("light.a", "Grid(1) // {{2}}"), Light("light.b", ')HF"; x')))
    one = spec(names)
    written = slots.text_of(doc(one))
    assert not set("$%#()/'") & set(written)
    assert json.loads(written) == doc(one)


def test_what_needs_an_install_is_said() -> None:
    now = slots.drawn(spec(timezone="America/Chicago"))
    tag = slots.config_tag(now)
    assert slots.reasons(now, tag, False) == []
    assert slots.reasons(now, None, False) == ["old"]
    assert slots.reasons(now, "nonsense", False) == ["old"]
    assert slots.reasons(now, tag, True) == ["letters"]
    assert slots.reasons(now, tag.replace("1;", "0;", 1), False) == ["version"]
    assert slots.reasons(spec(rotation=180), tag, False) == ["mounted"]
    assert slots.reasons(spec(home_assistant=False), tag, False) == ["home_assistant"]
    assert slots.reasons(spec(timezone="Asia/Tokyo"), tag, False) == ["time_zone"]
    # A zone nobody knew when it was built is not a reason.
    unknown = slots.config_tag(slots.drawn(spec()))
    assert slots.reasons(now, unknown, False) == []


def test_a_name_whose_letters_the_firmware_lacks_is_said_plainly() -> None:
    drawn = slots.drawn(spec(CHINESE, room="客厅"))
    poor = slots.document(slots.as_it_can_draw(drawn, ""))
    assert not any(slots.cjk_missing(text, "") for text in texts(poor))
    assert poor["lights"]["ids"] == doc(spec(CHINESE))["lights"]["ids"]
    full = slots.as_it_can_draw(drawn, slots.cjk_of(drawn))
    assert full == drawn


def test_ids_and_addresses() -> None:
    assert device_name("kitchen_remote") == "homeframe-kitchen-remote"
    assert len(device_name("a" * 80)) <= 31
    assert secret_name("kitchen-remote") == "homeframe_screen_key_kitchen_remote"
    assert secrets_lines("kitchen-remote", "hfs_k", "QUJD") == (
        'homeframe_screen_key_kitchen_remote: "hfs_k"\n'
        'homeframe_screen_api_kitchen_remote: "QUJD"\n')
    assert secrets_lines("kitchen-remote", "hfs_k", None).count("\n") == 1
    assert valid_server("http://192.0.2.10:8080/") == "http://192.0.2.10:8080"
    for bad in ("ftp://x", "http://x/path", "http://user@x", "http://x?y=1", "x"):
        with pytest.raises(ValueError):
            valid_server(bad)
    with pytest.raises(ValueError):
        config_yaml(spec(model="nope"))
    assert load(spec(server="https://home.example"))["http_request"]["verify_ssl"] is False


# --- the layout adds up -------------------------------------------------------------------


@pytest.mark.parametrize("board", sorted(BOARDS))
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_rows_fit_the_panel(board: str, case: str) -> None:
    _room, controls, with_ha, _h12 = CASES[case]
    controls = controls if with_ha else Controls()
    size = BOARDS[board]
    lay = layout_for(size.width, size.height, controls=bool(controls))
    assert lay.info_needs <= lay.info_h
    assert lay.body_font >= 16
    if not controls:
        return
    rows = needs(controls)
    assert rows <= 4
    assert rows * lay.row_h + (rows - 1) * lay.gap <= lay.pane_h
    # A finger fits a button (UI-STANDARDS: 48 px and up).
    assert lay.row_h >= 48 and lay.tile_w >= 48
    assert 3 * lay.tile_w + 2 * lay.gap <= lay.pane_w
    if lay.landscape:
        assert lay.info_w + lay.pane_w + 2 * lay.pad + lay.gap <= size.width
    else:
        assert lay.info_h + lay.pane_h + 2 * lay.pad + lay.gap <= size.height


# --- mounted upside down (#286) -------------------------------------------------------

def _touch_transform(board_id: str, rotation: int) -> dict:
    spec = Spec(id="s", name="S", model=board_id, server="http://192.0.2.10:8080",
                rotation=rotation)
    doc = yaml.load(config_yaml(spec), Loader=Loader)  # noqa: S506 - a test reading its own YAML
    return doc["touchscreen"][0].get("transform", {})


@pytest.mark.parametrize("board_id", sorted(BOARDS))
def test_upside_down_flips_both_mirrors_of_the_boards_own_transform(board_id: str) -> None:
    own = _touch_transform(board_id, 0)
    flipped = _touch_transform(board_id, 180)
    assert flipped == {
        "swap_xy": own.get("swap_xy", False),
        "mirror_x": not own.get("mirror_x", False),
        "mirror_y": not own.get("mirror_y", False),
    }


@pytest.mark.parametrize("board_id", sorted(BOARDS))
def test_the_rotation_is_lvgls_and_the_default_config_is_untouched(board_id: str) -> None:
    base = Spec(id="s", name="S", model=board_id, server="http://192.0.2.10:8080")
    plain = config_yaml(base)
    assert "rotation" not in plain
    assert BOARDS[board_id].touchscreen in plain
    turned = config_yaml(Spec(**{**base.__dict__, "rotation": 180}))
    assert yaml.load(turned, Loader=Loader)["lvgl"]["rotation"] == 180  # noqa: S506
    # Nothing else changes: the touchscreen block and the rotation line.
    assert len(turned.splitlines()) - len(plain.splitlines()) in (1, 5)


def test_a_quarter_turn_is_not_offered_and_a_bad_rotation_is_refused() -> None:
    from homeframe.esp.models import EspScreen

    assert all(b.rotations == (0, 180) for b in BOARDS.values())
    with pytest.raises(ValueError):
        EspScreen(id="a", name="A", model="guition_4848s040", rotation=90)
    assert EspScreen(id="a", name="A", model="guition_4848s040", rotation=180).rotation == 180


def _esphome_touch(touch: dict, raw_x: int, raw_y: int, width: int, height: int) -> tuple:
    """Where ESPHome's touchscreen (touchscreen.cpp, 2026.12) puts a raw reading:
    the axes swapped first, then each scaled between its calibration and
    mirrored, then onto the display's width and height."""
    transform, cal = touch["transform"], touch["calibration"]
    if transform["swap_xy"]:
        raw_x, raw_y = raw_y, raw_x

    def normalize(value: int, low: int, high: int, inverted: bool) -> int:
        out = (0 if value <= low else 0xFFF if value >= high
               else 0xFFF * (value - low) // (high - low))
        return 0xFFF - out if inverted else out

    x = normalize(raw_x, cal["x_min"], cal["x_max"], transform["mirror_x"])
    y = normalize(raw_y, cal["y_min"], cal["y_max"], transform["mirror_y"])
    return x * width // 0x1000, y * height // 0x1000


@pytest.mark.parametrize("board_id", ["cyd_2432s028r", "cyd_2432s028r_st7789",
                                      "cyd_2432s028r_ili9342"])
def test_the_cyds_touch_calibration_is_applied_at_both_mounts(board_id: str) -> None:
    """No CYD has been on our desk (#270): what a config can prove is that the
    calibration reaches ESPHome at both mounts, and that with ESPHome's own
    arithmetic its corners land on the screen's corners, the other way round
    when the screen is upside down."""
    for rotation, corner in ((0, (0, 0)), (180, (319, 239))):
        config = load(spec(model=board_id, rotation=rotation))
        (touch,) = config["touchscreen"]
        assert touch["calibration"] == {"x_min": 280, "x_max": 3860, "y_min": 340, "y_max": 3860}
        assert touch["transform"]["swap_xy"] is True
        assert touch["threshold"] == 400 and touch["display"] == "panel"
        # The raw reading of every touch is logged, to calibrate by.
        assert touch["on_touch"][0]["logger.log"]["args"] == ["touch.x_raw", "touch.y_raw"]
        assert config["lvgl"]["touchscreens"] == ["touch"]
        # The chip's axes are swapped: its raw y is the screen's x.
        low = _esphome_touch(touch, 340, 280, 320, 240)
        high = _esphome_touch(touch, 3860, 3860, 320, 240)
        assert low == corner
        assert high == (319 - corner[0], 239 - corner[1])
        # Halfway is the middle, at either mount.
        middle = _esphome_touch(touch, 2100, 2070, 320, 240)
        assert abs(middle[0] - 160) <= 1 and abs(middle[1] - 120) <= 1


# A CYD's tile (#270): 58 px wide, 50 inside, a 16 px font, two lines.
TILE, FONT = 50, 16


@pytest.mark.parametrize("name", [
    "Übergroße Deckenleuchte", "Крепкий кофе и работа", "استقبال الضيوف الكرام",
    "Bedside reading lamp", "Wunderschönes Wohnzimmer", "Desk lamp 2",
])
def test_a_name_with_spaces_wraps_only_at_spaces_and_says_when_it_is_cut(name: str) -> None:
    text = fitted(name, TILE, FONT, 2)
    # No word is wider than the line, so LVGL has no word to break.
    assert all(_text_width(w, FONT) <= TILE for w in text.split()), text
    if text != name:
        assert text.endswith("…")
        assert name.startswith(text[:-1])


def test_names_that_fit_are_left_alone() -> None:
    assert fitted("Movie night", TILE, FONT, 2) == "Movie night"
    assert fitted("Lamp", TILE, FONT, 2) == "Lamp"
    # A wide tile keeps a name its words all fit (the Guition's "Chamber light").
    assert fitted("BBL X2D Chamber light", 128, 20, 2) == "BBL X2D Chamber light"
    assert fitted("إضاءة الرف ٢", TILE, FONT, 2) == "إضاءة الرف ٢"
    assert fitted("客厅 吊灯 很长很长很长很长", TILE, FONT, 2) == "客厅 吊灯 很长很长很长很长"


def test_the_tile_shows_the_cut_name_and_its_font_holds_the_cut_letters() -> None:
    names = Controls(lights=(Light("light.a", "Übergroße Deckenleuchte"), Light("light.b", "Lamp")),
                     scenes=(Scene("scene.a", "استقبال الضيوف الكرام"),))
    one = spec(names, model="cyd_2432s028r")
    assert {"Über…", "است…"} <= set(texts(doc(one)))
    body = next(f for f in load(one)["font"] if f["id"] == "font_body")
    arabic = next(e["glyphs"] for e in body["extras"] if e["file"]["family"] == "Noto Sans Arabic")
    # ت followed by "…" is its final form, not the medial one in the whole name.
    assert "\uFE96" in arabic


def test_a_latin_name_in_an_arabic_house_takes_its_digits_from_inter() -> None:
    # Digits in the house's body font come from Noto Sans Arabic, which sits
    # about 0.4 em low in a Latin label (#270): those names use Inter's.
    names = Controls(lights=(Light("light.a", "Desk 2"), Light("light.b", "مصباح 2")))
    one = spec(names, model="cyd_2432s028r", words=ARABIC_WORDS)
    fonts = {f["id"]: f for f in load(one)["font"]}
    digits = {name: "".join(e["glyphs"] for e in fonts[name]["extras"])
              for name in ("font_body", "font_body_ar")}
    assert "2" not in digits["font_body"] and "2" in digits["font_body_ar"]
    desk, lamp = doc(one)["tiles"]
    assert desk["latin"] is True and "up" not in desk
    assert "latin" not in lamp and lamp["up"] is True and lamp["auto"] is True
    # An English house draws everything in the one font.
    assert all("latin" not in t for t in doc(spec(names, model="cyd_2432s028r"))["tiles"])
