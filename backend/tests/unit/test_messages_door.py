"""The doorbell's message on a phone: its picture and its reply buttons
(#400, messages/door.py and push.py), through a stand-in Home Assistant and a
stand-in ntfy. The words first; the picture only to whom it may go and where
it was allowed; a button once, for its own ring, and nothing but a reply.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from types import SimpleNamespace

import pytest

from homeframe.messages import door, push
from homeframe.models.person import PersonPush
from tests.unit.test_messages_push import make, run

PHONE = "notify.mobile_app_pixel_8"
JPEG = b"\xff\xd8 the door \xff\xd9"
STILL = door.Still(JPEG, "image/jpeg")


class Picture:
    """A ring's picture (door.RingPicture), ready after `after` seconds."""

    def __init__(self, still=STILL, entity=None, after=0.0) -> None:
        self._still, self._entity, self._after = still, entity, after
        self.asked = 0

    async def still(self, within=None):
        self.asked += 1
        if within is not None and self._after > within:
            await asyncio.sleep(within)
            return None
        await asyncio.sleep(self._after)
        return self._still

    async def ha_entity(self):
        self.asked += 1
        await asyncio.sleep(self._after)
        return self._entity


class Put:
    """The stand-in ntfy, taking files."""

    def __init__(self, status=200, after=0.0) -> None:
        self.status, self.after = status, after
        self.puts: list[tuple[str, bytes, dict]] = []

    async def __call__(self, url, body, headers):
        self.puts.append((url, body, headers))
        await asyncio.sleep(self.after)
        return self.status


def ring(house, *, picture=None, replies=(), why=None, now=None, text="Someone is at the door."):
    """Send Sam the doorbell's message, as moments/doorbell.py does."""
    said: list[str] = []

    async def say(words):
        said.append(words)
        return why

    clock = house.service.push._clock() if now is None else now  # noqa: SLF001
    note = door.door_note(picture, list(replies), say, clock)
    message = run(house, lambda: house.service.send(
        person="Sam", text=text, deliver="phone", sender="Front Door", door=note))
    return message, note, said


def ha_house(tmp_path, **kwargs):
    return make(tmp_path, push_to=PersonPush(ha_notify=PHONE), **kwargs)


def ntfy_house(tmp_path, *, allowed=True, url="https://ntfy.example.com", put=None):
    house = make(tmp_path, push_to=PersonPush(
        ntfy_url=url, ntfy_topic="sam", ntfy_doorbell=url if allowed else None))
    house.put = put or Put()
    house.service.push._put = house.put  # noqa: SLF001
    return house


def press(house, action):
    listener = house.ctx.ha.listeners[push.ACTION_EVENT]
    run(house, lambda: listener({"data": {"action": action}}))


# --- the Home Assistant app ------------------------------------------------------------


def test_the_words_go_first_and_the_same_notification_again_quietly_with_the_picture(
    tmp_path,
) -> None:
    house = ha_house(tmp_path)
    message, _note, _said = ring(house, picture=Picture(entity="camera.front_door"))
    words, pictured = (call["service_data"] for call in house.ctx.ha.calls)
    assert "image" not in words["data"] and "alert_once" not in words["data"]
    assert pictured["message"] == words["message"] == "Someone is at the door."
    assert pictured["data"]["tag"] == words["data"]["tag"] == f"homeframe-msg-{message.id}"
    # Home Assistant's own address, which the app opens with its own sign-in.
    assert pictured["data"]["image"] == "/api/camera_proxy/camera.front_door"
    assert pictured["data"]["entity_id"] == "camera.front_door"
    assert pictured["data"]["alert_once"] is True
    assert pictured["data"]["push"] == {"interruption-level": "passive", "sound": "none"}


def test_a_camera_home_assistant_does_not_have_goes_by_a_link_for_that_message(tmp_path) -> None:
    house = ha_house(tmp_path)
    message, _note, _said = ring(house, picture=Picture())
    link = house.ctx.ha.calls[1]["service_data"]["data"]["image"]
    base, _, name = link.rpartition("/")
    assert base == f"https://hadash.example.com/api/messages/{message.id}/picture"
    assert len(name.partition(".")[0]) >= 43 and name.endswith(".jpg")
    pictures = house.service.push.pictures
    assert pictures.read(message.id, name).body == JPEG
    assert pictures.read(message.id, "x" + name) is None
    assert pictures.read("ffffffffffff", name) is None
    # Gone with the message.
    run(house, lambda: house.service.cancel(message.id))
    assert pictures.read(message.id, name) is None


def test_with_no_way_to_hand_it_over_or_no_picture_it_is_the_words_alone(tmp_path) -> None:
    house = ha_house(tmp_path, hosts=())
    ring(house, picture=Picture())
    assert len(house.ctx.ha.calls) == 1
    house = ha_house(tmp_path / "none")
    ring(house, picture=Picture(still=None))
    assert len(house.ctx.ha.calls) == 1


def test_a_message_seen_before_the_picture_came_is_not_put_back(tmp_path) -> None:
    house = ha_house(tmp_path)

    async def go():
        await house.service.push.start()
        note = door.door_note(Picture(entity="camera.front_door", after=0.05), [], None, 0)
        message = house.service.send(person="Sam", text="Ding", deliver="phone", door=note)
        await asyncio.sleep(0.02)
        house.service.cancel(message.id)
        await house.service.push.settle()

    asyncio.run(go())
    assert [c["service_data"]["message"] for c in house.ctx.ha.calls] == [
        "Ding", "clear_notification"]


def test_a_group_of_phones_is_sent_the_words_alone(tmp_path) -> None:
    house = make(tmp_path, push_to=PersonPush(ha_notify="notify.family"))
    ring(house, picture=Picture(entity="camera.front_door"), replies=["Be right there"])
    [call] = house.ctx.ha.calls
    assert [a["title"] for a in call["service_data"]["data"]["actions"]] == ["Got it"]


def test_a_link_lasts_minutes_and_a_few_reads() -> None:
    now = [0.0]
    links = door.PictureLinks(lambda: now[0])
    name = links.make("a", STILL)
    assert links.read("a", name) is STILL
    now[0] = door.LINK_SECONDS
    assert links.read("a", name) is None
    name = links.make("a", STILL)
    assert [links.read("a", name) is not None for _ in range(door.LINK_READS + 1)] == (
        [True] * door.LINK_READS + [False])


# --- the buttons ---------------------------------------------------------------------


def test_a_reply_is_said_once_and_the_message_is_seen(tmp_path) -> None:
    house = ha_house(tmp_path)
    message, _note, said = ring(house, replies=["Be right there", "Leave it", "No thanks"])
    [call] = house.ctx.ha.calls
    actions = call["service_data"]["data"]["actions"]
    # Android and ntfy show three buttons.
    assert [a["title"] for a in actions] == ["Be right there", "Leave it", "Got it"]
    assert all(set(a) == {"action", "title"} for a in actions)
    press(house, actions[1]["action"])
    assert said == ["Leave it"]
    assert house.service.message(message.id).status == "seen"
    press(house, actions[1]["action"])
    press(house, actions[0]["action"])
    assert said == ["Leave it"]
    # And the phone is not told otherwise: the last it heard was to clear it.
    assert house.ctx.ha.calls[-1]["service_data"]["message"] == "clear_notification"


def test_the_same_press_heard_twice_at_once_is_said_once() -> None:
    said = []

    async def go():
        async def say(words):
            said.append(words)
            await asyncio.sleep(0.01)

        note = door.door_note(None, ["Hello"], say, 0.0)
        key = note.replies[0][0]
        assert await asyncio.gather(note.press(key, 1.0), note.press(key, 1.0)) == [None, "pressed"]

    asyncio.run(go())
    assert said == ["Hello"]


def test_a_button_is_for_a_few_minutes_and_an_unknown_one_says_nothing(tmp_path) -> None:
    house = ha_house(tmp_path)
    message, note, said = ring(house, replies=["Be right there"], now=1000.0)
    key = note.replies[0][0]
    house.service.push._clock = lambda: 1000.0 + door.REPLY_SECONDS + 1  # noqa: SLF001
    press(house, f"HOMEFRAME_DOOR_{message.id}_{key}")
    assert said == [] and house.service.message(message.id).status == "showing"
    # The phone took the notification away: it says nothing came of it.
    told = house.ctx.ha.calls[-1]["service_data"]
    assert told["message"] == "That ring is over. Nothing was said at the door."
    assert [a["title"] for a in told["data"]["actions"]] == ["Got it"]
    house.service.push._clock = lambda: 1000.0  # noqa: SLF001
    press(house, f"HOMEFRAME_DOOR_{message.id}_nope")
    press(house, f"HOMEFRAME_DOOR_ffffffffffff_{key}")
    press(house, "HOMEFRAME_DOOR_lock.front_door")
    assert said == []


def test_a_speaker_that_did_not_take_it_can_be_tried_again(tmp_path) -> None:
    house = ha_house(tmp_path)
    message, _note, said = ring(house, replies=["Be right there"], why="speaker_failed")
    action = house.ctx.ha.calls[0]["service_data"]["data"]["actions"][0]["action"]
    press(house, action)
    told = house.ctx.ha.calls[-1]["service_data"]
    assert told["message"] == "The speaker at the door didn't take it. Nothing was said there."
    assert told["data"]["actions"][0]["action"] == action
    assert house.service.message(message.id).status == "showing"
    press(house, action)
    assert said == ["Be right there"] * 2


# --- ntfy -------------------------------------------------------------------------------


def test_ntfy_gets_one_message_with_the_picture_when_both_are_quick(tmp_path) -> None:
    house = ntfy_house(tmp_path)
    house.secrets.set(push.ntfy_token_key("person_sam"), "tk_secret")
    message, _note, _said = ring(
        house, picture=Picture(), replies=["Bin gleich da", "Später"], text="Jemand ist da: Tür")
    assert house.ntfy.posts == []
    [(url, body, headers)] = house.put.puts
    assert (url, body) == ("https://ntfy.example.com/sam", JPEG)
    assert headers["Authorization"] == "Bearer tk_secret"
    assert headers["Filename"] == "door.jpg" and headers["Priority"] == "3"
    assert headers["X-Sequence-ID"] == f"homeframe-msg-{message.id}"
    assert all(value.isascii() for value in headers.values())
    encoded = headers["Message"].removeprefix("=?UTF-8?B?").removesuffix("?=")
    assert base64.b64decode(encoded).decode() == "Jemand ist da: Tür"
    actions = json.loads(headers["Actions"])
    assert [a["label"] for a in actions] == ["Bin gleich da", "Später", "Got it"]
    assert actions[0]["url"].startswith(
        f"https://hadash.example.com/api/messages/{message.id}/reply?k=")
    assert all(a["method"] == "POST" for a in actions)
    assert house.service.message(message.id).pushed == ["ntfy"]


def test_an_ntfy_server_nobody_allowed_is_sent_the_words_as_ever(tmp_path) -> None:
    house = ntfy_house(tmp_path, allowed=False, url="https://ntfy.sh")
    picture = Picture()
    ring(house, picture=picture, replies=["Be right there"])
    [(_url, body, _headers)] = house.ntfy.posts
    assert [a["label"] for a in body["actions"]] == ["Got it"]
    assert "sequence_id" not in body
    assert house.put.puts == [] and picture.asked == 0


def test_a_server_allowed_before_is_asked_about_again_after_a_change() -> None:
    allowed = PersonPush(ntfy_url="https://ntfy.lan", ntfy_topic="t", ntfy_doorbell="https://ntfy.lan")
    assert allowed.ntfy_door
    assert not allowed.model_copy(update={"ntfy_url": "https://ntfy.sh"}).ntfy_door


def test_a_late_picture_takes_the_place_of_the_words_quietly(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(push, "PICTURE_GRACE", 0.01)
    house = ntfy_house(tmp_path)
    message, _note, _said = ring(house, picture=Picture(after=0.05))
    [(_url, body, _headers)] = house.ntfy.posts
    [(_url, _bytes, headers)] = house.put.puts
    assert body["sequence_id"] == headers["X-Sequence-ID"] == f"homeframe-msg-{message.id}"
    assert headers["Priority"] == "2"


def test_a_slow_or_refusing_server_never_holds_the_words(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(push, "UPLOAD_GRACE", 0.01)
    slow = ntfy_house(tmp_path / "slow", put=Put(after=0.05))
    ring(slow, picture=Picture())
    assert len(slow.ntfy.posts) == 1 and len(slow.put.puts) == 2
    refusing = ntfy_house(tmp_path / "no", put=Put(status=400))
    message, _note, _said = ring(refusing, picture=Picture())
    assert len(refusing.ntfy.posts) == 1 and len(refusing.put.puts) == 1
    assert refusing.service.message(message.id).pushed == ["ntfy"]


def test_nothing_about_the_picture_or_the_buttons_is_logged(tmp_path, caplog, capsys) -> None:
    caplog.set_level(logging.DEBUG)
    house = ha_house(tmp_path)
    _message, note, _said = ring(house, picture=Picture(), replies=["Be right there"])
    link = house.ctx.ha.calls[1]["service_data"]["data"]["image"]
    out = capsys.readouterr()
    logged = caplog.text + out.out + out.err
    assert link.rpartition("/")[2] not in logged and note.replies[0][0] not in logged


# --- the ring's picture -------------------------------------------------------------


class Frigate:
    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.asked = 0

    async def snapshot(self, camera, *, height=None):
        self.asked += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


class Cameras:
    def __init__(self, taken) -> None:
        self.taken = list(taken)

    async def cameras(self, *, fresh=False):
        return []

    async def still_taken(self, entity_id, height=None):
        return JPEG, "image/jpeg", self.taken.pop(0) if len(self.taken) > 1 else self.taken[0]


def ring_picture(ctx, camera):
    picture = door.RingPicture(ctx, camera, clock=lambda: 1000.0)
    picture.every, picture.within = 0.01, 0.1
    return picture


def registry(*entities):
    return SimpleNamespace(snapshot=SimpleNamespace(
        entities={e: SimpleNamespace(disabled=False) for e in entities}))


def test_one_ring_is_one_read_and_a_camera_that_stumbles_is_asked_again() -> None:
    frigate = Frigate(RuntimeError("busy"), (JPEG, "image/jpeg"))
    ctx = SimpleNamespace(frigate=frigate, registry=registry())

    async def go():
        picture = ring_picture(ctx, "front_door")
        stills = await asyncio.gather(picture.still(), picture.still())
        return stills, await picture.ha_entity()

    stills, entity = asyncio.run(go())
    assert [s.body for s in stills] == [JPEG, JPEG] and frigate.asked == 2
    assert entity is None, "Home Assistant has no such camera"


def test_a_camera_that_never_answers_is_given_up_whatever_the_clock_does(monkeypatch) -> None:
    """Counted, not only timed: a clock that stands still and a sleep that
    returns at once cannot keep it asking."""
    frigate = Frigate(RuntimeError("down"))
    ctx = SimpleNamespace(frigate=frigate, registry=registry())
    nap = asyncio.sleep

    async def go():
        picture = door.RingPicture(ctx, "front_door")
        monkeypatch.setattr(door.asyncio, "sleep", lambda _seconds: nap(0))
        monkeypatch.setattr(door, "time", SimpleNamespace(monotonic=lambda: 5.0))
        return await picture.still()

    assert asyncio.run(go()) is None
    assert frigate.asked == int(door.PICTURE_WITHIN_SECONDS / door.PICTURE_EVERY_SECONDS)


def test_waiting_for_the_sends_ends_when_one_has_just_finished(tmp_path) -> None:
    """Gathering finished tasks does not yield: it used to spin for good."""
    push_service = ha_house(tmp_path).service.push

    async def go():
        done = asyncio.get_running_loop().create_task(asyncio.sleep(0))
        await done
        push_service._tasks.add(done)  # noqa: SLF001 - finished, its callback still to run
        asyncio.get_running_loop().call_soon(push_service._tasks.discard, done)  # noqa: SLF001
        await push_service.settle()

    asyncio.run(go())


@pytest.mark.parametrize(("body", "kind"), [
    (b"<html>", "text/html"), (b"", "image/jpeg"),
    (b"x" * (door.PICTURE_MAX_BYTES + 1), "image/jpeg")])
def test_what_is_not_a_picture_a_phone_can_show_is_none(body, kind) -> None:
    ctx = SimpleNamespace(frigate=Frigate((body, kind)), registry=registry())
    assert asyncio.run(ring_picture(ctx, "front_door").still()) is None


def test_yesterdays_visitor_is_never_sent(monkeypatch) -> None:
    from homeframe.ha import cameras

    service = Cameras([1000.0 - 86400])
    monkeypatch.setattr(cameras, "cameras_of", lambda _ctx: service)
    ctx = SimpleNamespace(registry=registry("camera.front_door"))

    async def go(camera):
        picture = ring_picture(ctx, camera)
        return await picture.still(), await picture.ha_entity()

    assert asyncio.run(go("camera.front_door")) == (None, None)
    # A battery doorbell's picture comes a moment after the press.
    service.taken = [1000.0 - 86400, 1003.0]
    still, entity = asyncio.run(go("camera.front_door"))
    assert still.body == JPEG and entity == "camera.front_door"


def test_frigates_camera_is_found_in_home_assistant_by_its_own_name_only() -> None:
    ctx = SimpleNamespace(registry=registry("camera.front_door", "camera.front_door_cam"))
    assert door.ha_twin(ctx, "Front-Door") == "camera.front_door"
    assert door.ha_twin(ctx, "front") is None
