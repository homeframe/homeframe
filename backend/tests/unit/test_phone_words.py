"""What Homeframe says on a phone, in the language of whoever it is for (#400,
messages/words.py): the account's choice, else the house's, else English; what
a household wrote is sent as it wrote it.
"""

from __future__ import annotations

import string
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from homeframe.deliveries import words as packages
from homeframe.deliveries.service import delivered
from homeframe.eink.words import language
from homeframe.house_records import remind
from homeframe.house_records.store import Appliance
from homeframe.messages import apns, words
from homeframe.models.appearance import Appearance
from homeframe.models.person import PersonPush
from homeframe.tv.other_input import phone_line
from homeframe.voice import action_words
from tests.unit.test_messages_door import JPEG, PHONE, Picture, ha_house, ntfy_house, press, ring
from tests.unit.test_messages_push import make, run

TAGS = ("en-US", "de", "ar", "sv", "ja", "zh", "zh-Hant")


def speaks(house, locale, home="en-US"):
    """Sam's account chose `locale`; the house says `home`."""
    account = SimpleNamespace(id="sam", person_entity_id="person.sam", locale=locale)
    house.ctx.users = SimpleNamespace(list_ids=lambda: ["sam"], get=lambda _id: account)
    house.ctx.appearance = SimpleNamespace(get=lambda: Appearance(locale=home))
    return house


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("tag", TAGS)
def test_every_language_has_every_sentence_with_its_blanks(tag) -> None:
    table = words.WORDS[language(tag)]
    for key, english in words.WORDS["en"].items():
        assert key in table, f"{tag} lacks {key}"
        assert fields(table[key]) == fields(english), f"{tag} {key}"
    assert not [key for key in packages.WORDS["en"]
                if key.startswith(("alert_", "reason_", "sender"))
                and key not in packages.WORDS[language(tag)]]


def test_the_door_reads_on_a_phone_as_it_does_on_a_tv() -> None:
    for tag in ("en", "de", "ar", "sv"):
        assert words.WORDS[tag]["door"] == action_words.WORDS[tag]["tv_alert.door"] + "."


def test_the_language_is_the_accounts_then_the_houses_then_english(tmp_path) -> None:
    house = make(tmp_path, push_to=PersonPush())
    assert words.person_tag(house.ctx, "person.sam") == "en-US", "a bare app"
    assert words.person_tag(speaks(house, "ar-EG", "de").ctx, "person.sam") == "ar-EG"
    assert words.person_tag(speaks(house, None, "de").ctx, "person.sam") == "de"
    assert words.person_tag(speaks(house, "xx", "sv").ctx, "person.sam") == "sv"
    assert words.person_tag(speaks(house, "ja", "sv").ctx, "person.jo") == "sv"
    assert words.say("fr", "got_it") == "Got it"


def test_a_notification_is_in_their_language_and_the_message_as_written(tmp_path) -> None:
    house = speaks(make(tmp_path, push_to=PersonPush(
        ha_notify=PHONE, ntfy_url="https://ntfy.example.com", ntfy_topic="sam")), "de")
    message = run(house, lambda: house.service.send(
        person="Sam", text="Dinner at 7", sender="Alex"))
    sent = house.ctx.ha.calls[0]["service_data"]
    assert (sent["title"], sent["message"]) == ("Von Alex", "Dinner at 7")
    assert [a["title"] for a in sent["data"]["actions"]] == ["Verstanden"]
    _url, body, _headers = house.ntfy.posts[0]
    assert (body["title"], body["message"]) == ("Von Alex", "Dinner at 7")
    assert [a["label"] for a in body["actions"]] == ["Verstanden"]
    alert = apns.alert_payload(house.ctx, message)["aps"]["alert"]
    assert alert == {"title": "Von Alex", "body": "Dinner at 7"}


def test_nobody_named_is_said_in_their_language_too(tmp_path) -> None:
    house = speaks(make(tmp_path, push_to=PersonPush(ha_notify=PHONE)), None, "sv")
    run(house, lambda: house.service.send(person="Sam", text="Hej"))
    assert house.ctx.ha.calls[0]["service_data"]["title"] == "Ett meddelande till dig"


def test_a_reply_not_said_says_why_in_their_language_and_keeps_the_households_replies(
    tmp_path,
) -> None:
    house = speaks(ha_house(tmp_path), "ar")
    message, note, _said = ring(house, replies=["Be right there"], why="failed")
    buttons = house.ctx.ha.calls[0]["service_data"]["data"]["actions"]
    assert [b["title"] for b in buttons] == ["Be right there", "فهمت"]
    press(house, f"HOMEFRAME_DOOR_{message.id}_{note.replies[0][0]}")
    told = house.ctx.ha.calls[-1]["service_data"]
    assert told["message"] == words.WORDS["ar"]["not_said"]


def test_ntfys_picture_carries_the_same_words_in_its_headers(tmp_path) -> None:
    house = speaks(ntfy_house(tmp_path), "ja")
    ring(house, picture=Picture(), replies=["Be right there"])
    [(_url, body, headers)] = house.put.puts
    assert body == JPEG and "\\u4e86\\u89e3" in headers["Actions"]
    assert headers["Title"].startswith("=?UTF-8?B?")


@pytest.mark.parametrize(("tag", "said"), [
    ("en-US", "Someone is at the front door."), ("de", "Front Door: Jemand ist da."),
    ("sv", "Någon är vid Front Door."), ("ja", "Front Doorにどなたかいます。"),
    ("ar", "شخص ما عند \u2068Front Door\u2069."),
])
def test_the_doors_line(tag, said) -> None:
    assert words.at_the_door(tag, "the front door", "Front Door") == said


def test_a_door_with_no_name_of_its_own() -> None:
    assert words.at_the_door("de", "the door") == "Tür: Jemand ist da."
    assert words.at_the_door("en-GB", "the door") == "Someone is at the door."


def test_why_a_reply_was_not_said_has_words_for_every_reason() -> None:
    for why in ("over", "too_soon", "not_allowed"):
        assert words.not_said("de", why) == words.WORDS["de"][f"not_said_{why}"]
    for why in ("failed", "speaker_failed", "no_speaker", "no_tts"):
        assert words.not_said("de", why) == words.WORDS["de"]["not_said"]


def test_a_warranty_writes_its_date_and_days_the_languages_way() -> None:
    item = Appliance(id="a", name="Miele", warranty_ends="2027-01-13")
    day = date(2026, 12, 14)
    assert remind.words(item, day) == "The warranty on Miele ends in 30 days, on January 13."
    assert remind.words(item, day, "de") == "Die Garantie endet in 30 Tagen, am 13. Januar: Miele."
    assert remind.words(item, date(2027, 1, 12), "sv").startswith("Garantin går ut i morgon, ")
    assert "٣٠ يومًا" in remind.words(item, day, "ar-EG")
    assert "يومين" in remind.words(item, date(2027, 1, 11), "ar")
    assert remind.words(item, date(2027, 1, 13), "zh") == "保修今天到期：Miele。"


def test_packages_in_each_phones_own_language() -> None:
    assert delivered("en-US", ["UPS", "DHL"]) == ("2 packages delivered", "UPS and DHL")
    assert delivered("de", ["UPS", "DHL"]) == ("2 Pakete zugestellt", "UPS und DHL")
    assert delivered("zh", ["UPS"])[0] == "包裹已送达"
    # An ESP32 screen's font carries only what such a screen shows.
    assert "雨" not in packages.glyphs("zh") and "口" in packages.glyphs("zh")


def test_an_alert_from_a_tv_on_another_input() -> None:
    ring_chip = {"key": "doorbell-front", "title": "Someone is at the front door",
                 "door": {"place": "the front door", "name": "Haustür", "lang": "de"}}
    assert phone_line(ring_chip, "en-US") == "Someone is at the front door."
    assert phone_line(ring_chip, "de") == "Haustür: Jemand ist da."
    # An alert's own words: the house's, or the household's.
    assert phone_line({"title": "Waschmaschine fertig"}, "en-US") == "Waschmaschine fertig"


def test_a_camera_rules_notification_is_in_the_language_of_whose_phone_it_is() -> None:
    sam = SimpleNamespace(entity_id="person.sam", push=PersonPush(ha_notify=PHONE))
    account = SimpleNamespace(person_entity_id="person.sam", locale="de")
    ctx = SimpleNamespace(
        people=SimpleNamespace(list=lambda: [sam]),
        users=SimpleNamespace(list_ids=lambda: ["sam"], get=lambda _id: account),
        appearance=SimpleNamespace(get=lambda: Appearance(locale="sv")))
    assert words.service_tag(ctx, PHONE) == "de"
    assert words.service_tag(ctx, "notify.family") == "sv", "a group's: the house's"
    english = "Someone at the driveway"
    assert words.camera_seen("de", "person", "driveway", english) == "Driveway: Jemand ist da"
    assert words.camera_seen("en-US", "person", "driveway", english) == english
    assert words.camera_seen("de", "dog", "driveway", "A dog at the driveway") == (
        "A dog at the driveway")
    at = datetime(2026, 12, 14, 16, 5)
    assert words.time_of_day(ctx, "de", at, "4:05 PM") == "16:05"
    assert words.time_of_day(ctx, "en-US", at, "4:05 PM") == "4:05 PM"
