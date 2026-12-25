"""Push to talk to speakers (#313): a grown-up's screen sends a clip, the
speakers picked play it through Home Assistant, and the clip is served by a
random address for a short time only.

Everything is the test double's house: no real speaker plays anything.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from homeframe.api import speaker_talk
from tests.conftest import AdminClient, without_session
from tests.doubles.mock_ha import VALID_TOKEN, MockHA
from tests.integration.test_alarms_api import as_panel
from tests.integration.test_permissions_enforcement import (
    assign,
    ha,  # noqa: F401 - the fixture
    wait_for_registry,
)

SPEAKER = "media_player.living_room"


def wav(seconds: float = 1.0) -> bytes:
    rate = 16_000
    data = b"\0\0" * int(rate * seconds)
    header = (b"RIFF" + (36 + len(data)).to_bytes(4, "little") + b"WAVEfmt "
              + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little")
              + rate.to_bytes(4, "little") + (rate * 2).to_bytes(4, "little")
              + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
              + b"data" + len(data).to_bytes(4, "little"))
    return header + data


@pytest.fixture
def screen(admin_client: AdminClient, ha: MockHA, monkeypatch) -> tuple[AdminClient, str]:  # noqa: F811
    from homeframe.alarms import effects

    admin_client.post("/api/setup/ha", json={"base_url": ha.http_url, "token": VALID_TOKEN})
    made = admin_client.post("/api/panels", json={"id": "kitchen", "name": "Kitchen"})
    assert made.status_code == 201, made.text
    wait_for_registry(admin_client)
    monkeypatch.setattr(effects, "speaker_base", lambda settings: "http://10.0.0.5:8080")
    speaker_talk._clips.clear()  # noqa: SLF001
    return admin_client, made.json()["token"]


def send(admin: AdminClient, token: str, to: list[str], body: bytes | None = None):
    with without_session(admin) as anon:
        headers = {**as_panel(anon, token), "Content-Type": "audio/wav"}
        content = wav() if body is None else body
        return anon.post("/api/speaker-talk", params={"to": to}, content=content, headers=headers)


def test_a_grown_up_s_screen_talks_on_the_speakers_it_picks(screen, ha) -> None:  # noqa: F811
    admin, token = screen
    with without_session(admin) as anon:
        listed = anon.get("/api/speaker-talk", headers=as_panel(anon, token)).json()
    assert listed["allowed"] is True
    assert SPEAKER in [s["entity_id"] for s in listed["speakers"]]
    sent = send(admin, token, [SPEAKER])
    assert sent.status_code == 200, sent.text
    assert sent.json() == {"played": [SPEAKER]}
    [call] = [c for c in ha.service_calls if c.domain == "media_player"]
    assert call.service == "play_media"
    url = call.service_data["media_content_id"]
    assert url.startswith("http://10.0.0.5:8080/api/speaker-talk/clips/") and url.endswith(".wav")
    # The speaker fetches it with no sign-in ...
    path = url.removeprefix("http://10.0.0.5:8080")
    with without_session(admin) as anon:
        fetched = anon.get(path)
        assert fetched.status_code == 200 and fetched.content == wav()
        assert anon.get("/api/speaker-talk/clips/" + "0" * 32 + ".wav").status_code == 404


def test_the_clip_is_deleted_once_it_has_played(screen, monkeypatch) -> None:
    admin, token = screen
    assert send(admin, token, [SPEAKER]).status_code == 200
    [token_sent] = list(speaker_talk._clips)  # noqa: SLF001
    later = speaker_talk._now() + 1 + speaker_talk.KEEP_AFTER_SECONDS + 1  # noqa: SLF001
    monkeypatch.setattr(speaker_talk, "_now", lambda: later)
    with without_session(admin) as anon:
        assert anon.get(f"/api/speaker-talk/clips/{token_sent}.wav").status_code == 404
    assert speaker_talk._clips == {}  # noqa: SLF001


def test_a_kid_s_screen_is_refused_and_offered_nothing(screen, ha) -> None:  # noqa: F811
    admin, token = screen
    assign(admin, screens={"panel:kitchen": {"profile": "kid"}})
    with without_session(admin) as anon:
        assert anon.get("/api/speaker-talk", headers=as_panel(anon, token)).json() == {
            "allowed": False, "speakers": []}
    assert send(admin, token, [SPEAKER]).status_code == 403
    assert [c for c in ha.service_calls if c.domain == "media_player"] == []


def test_only_real_speakers_and_only_a_short_wav(screen, ha) -> None:  # noqa: F811
    admin, token = screen
    assert send(admin, token, []).status_code == 422
    assert send(admin, token, ["light.kitchen_main"]).status_code == 422
    assert send(admin, token, ["media_player.nowhere"]).status_code == 404
    assert send(admin, token, [SPEAKER], b"not a wav").status_code == 422
    assert send(admin, token, [SPEAKER], wav(25)).status_code in (413, 422)
    assert [c for c in ha.service_calls if c.domain == "media_player"] == []


def test_music_assistant_s_speakers_come_first_and_announce(monkeypatch) -> None:
    def entity(entity_id, name, platform, device_class=None):
        return SimpleNamespace(entity_id=entity_id, name=name, area_name=None, platform=platform,
                               device_class=device_class)

    registry = SimpleNamespace(search=lambda domains: [
        entity("media_player.attic", "Attic", "sonos"),
        entity("media_player.kitchen_ma", "Kitchen", "music_assistant"),
        entity("media_player.living_tv", "Living room TV", "androidtv", "tv"),
    ])
    listed = speaker_talk.speakers(SimpleNamespace(registry=registry))
    assert [s["entity_id"] for s in listed] == ["media_player.kitchen_ma", "media_player.attic"]
    assert listed[0]["music_assistant"] is True
