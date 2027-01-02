"""What is said to a Samsung Frame (#398, art_tv/client.py), against the
pretend 2021 and 2022 TVs: pairing, both ways of answering, a picture over its
own socket, refusals, and a token that never reaches a log."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

import pytest

from homeframe.art_tv import client as art_client
from homeframe.art_tv.client import FrameTv, FrameTvError
from tests.doubles.fake_frame_tv import TOKEN, FakeFrameTv


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(art_client, "TLS_SOCKET_DELAY", 0.0)
    monkeypatch.setattr(art_client, "REPLY_TIMEOUT", 0.5)
    monkeypatch.setattr(art_client, "ADDED_TIMEOUT", 0.5)


@pytest.fixture(params=[2021, 2022])
async def tv(request) -> AsyncIterator[FakeFrameTv]:
    fake = FakeFrameTv(year=request.param)
    await fake.start()
    yield fake
    await fake.stop()


async def test_it_reads_what_the_tv_says_of_itself(tv: FakeFrameTv) -> None:
    about = await tv.client("", "").about()
    assert (about.year, about.frame, about.power) == (tv.year, True, "on")
    assert (about.width, about.height) == (3840, 2160)
    assert about.name == 'Hall "Frame"'
    assert about.id == tv.device_id


async def test_pairing_waits_for_allow_and_presses_no_key(tv: FakeFrameTv) -> None:
    tv.knows.clear()
    client = tv.client("", "")
    assert await client.pair() == TOKEN
    assert tv.prompts == 1
    async with client.art() as art:
        assert await art.showing_art()
    assert tv.prompts == 1, "the token is used, not asked for again"
    assert tv.keys == []


@pytest.mark.parametrize("answer", ["deny", "nothing"])
async def test_a_no_or_no_answer_is_not_paired(tv: FakeFrameTv, answer: str) -> None:
    tv.knows.clear()
    tv.answer = answer
    with pytest.raises(FrameTvError) as said:
        await tv.client("", "").pair(timeout=0.5)
    assert said.value.code == "not_paired"


async def test_a_token_the_tv_forgot_asks_nothing_on_the_screen(tv: FakeFrameTv) -> None:
    tv.knows.clear()
    with pytest.raises(FrameTvError) as said:
        async with tv.client("", TOKEN).art():
            pass
    assert said.value.code == "not_paired"
    assert tv.prompts == 0


async def test_a_picture_is_sent_chosen_and_deleted(tv: FakeFrameTv) -> None:
    async with tv.client("", TOKEN).art() as art:
        assert await art.version() == (2 if tv.old else 4)
        assert not await art.own_slideshow()
        assert not await art.upright()
        new = await art.upload(b"x" * 200_000, "2027:01:02 08:00:00")
        assert tv.files[new] == b"x" * 200_000
        assert (await art.contents())[new] == "2027:01:02 08:00:00"
        await art.select(new)
        assert await art.current() == new
        await art.delete([new])
        assert set(await art.contents()) == {"MY_F0001", "SAM-F0206"}


async def test_the_tvs_own_slideshow_and_turning_are_read(tv: FakeFrameTv) -> None:
    tv.slideshow, tv.rotation = "180", 2
    async with tv.client("", TOKEN).art() as art:
        assert await art.own_slideshow()
        assert await art.upright()


@pytest.mark.parametrize(("code", "name"), [("-11", "storage_full"), ("-10", "busy"),
                                            ("-2", "terms"), ("-7", "failed")])
async def test_a_refusal_says_why(tv: FakeFrameTv, code: str, name: str) -> None:
    tv.send_error = code
    async with tv.client("", TOKEN).art() as art:
        with pytest.raises(FrameTvError) as said:
            await art.upload(b"x", "2027:01:02 08:00:00")
    assert said.value.code == name


async def test_an_empty_list_is_no_pictures(tv: FakeFrameTv) -> None:
    tv.pictures.clear()
    async with tv.client("", TOKEN).art() as art:
        assert await art.contents() == {}


async def test_nothing_at_the_address_is_unreachable(tv: FakeFrameTv) -> None:
    await tv.stop()
    client = tv.client("", TOKEN)
    with pytest.raises(FrameTvError) as said:
        await client.about()
    assert said.value.code == "unreachable"


async def test_no_log_line_holds_the_token(tv: FakeFrameTv, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    async with tv.client("", TOKEN).art() as art:
        await art.showing_art()
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("port", ["22", "0", "99999", "x", None])
async def test_a_picture_goes_to_no_other_kind_of_port(port: object) -> None:
    with pytest.raises(FrameTvError) as said:
        await FrameTv("127.0.0.1").send_bytes({"port": port, "key": "k"}, {}, b"x")
    assert said.value.code == "failed"
