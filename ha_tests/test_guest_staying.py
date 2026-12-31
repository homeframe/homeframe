"""A room's Guest staying switch (#410, switch.py): one per room that offers
it, on the server's device, for a household's own automations to check."""

from __future__ import annotations

import copy
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.homeframe.const import DOMAIN

from .conftest import API, INFO, SCREENS, SERVER_ID, device_for, posted
from .harness import AiohttpClientMocker, MockConfigEntry

OFFICE = {"id": "office", "name": "Office", "on": True, "until": "2027-01-01T11:00:00-08:00"}


def _screens(stays: list[dict[str, Any]] | None) -> dict[str, Any]:
    body = copy.deepcopy(SCREENS)
    if stays is not None:
        body["guest_stay"] = stays
    return body


async def _poll(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker,
                entry: MockConfigEntry, stays: list[dict[str, Any]] | None,
                *, first: bool = False) -> None:
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/info", json=INFO)
    aioclient_mock.get(f"{API}/screens", json=_screens(stays))
    aioclient_mock.post(f"{API}/voice/report", json={"screens": []})
    aioclient_mock.post(f"{API}/guest_stay", json={**OFFICE, "on": False, "until": None})
    if first:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    else:
        await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def _entity_id(hass: HomeAssistant, room: str) -> str | None:
    return er.async_get(hass).async_get_entity_id("switch", DOMAIN,
                                                  f"{SERVER_ID}:guest_stay:{room}")


async def test_a_switch_per_room_that_offers_it(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _poll(hass, aioclient_mock, config_entry, [OFFICE], first=True)
    entity_id = _entity_id(hass, "office")
    state = hass.states.get(entity_id)
    assert state.state == "on"
    assert state.attributes["until"] == OFFICE["until"]
    assert state.attributes["room"] == "office"
    assert state.attributes["friendly_name"] == "Homeframe Guest staying in Office"
    server = device_for(dr.async_get(hass), (DOMAIN, SERVER_ID), config_entry.entry_id)
    assert er.async_get(hass).async_get(entity_id).device_id == server.id

    # Turned off from Home Assistant: Homeframe is asked, and the switch follows.
    await hass.services.async_call("switch", "turn_off", {"entity_id": entity_id},
                                   blocking=True)
    assert posted(aioclient_mock, "guest_stay") == [{"room": "office", "on": False}]

    # The room no longer offers it: unavailable, not gone.
    await _poll(hass, aioclient_mock, config_entry, [])
    assert hass.states.get(entity_id).state == "unavailable"


async def test_a_server_older_than_it_has_no_switch(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> None:
    await _poll(hass, aioclient_mock, config_entry, None, first=True)
    assert _entity_id(hass, "office") is None
