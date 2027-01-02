"""A Frame's Paused switch: on holds the current photo, off resumes the slideshow.

And a room's **Guest staying** switch (#410), on the server's device, one per
room that offers it: while on, Homeframe's own automatic lights leave that
room alone, and a household's own automations can check it as a condition.
`until` says when it turns itself off (None: when turned off). It comes
with the 30-second poll; a room no longer offered goes unavailable."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import HomeframeError
from .const import DOMAIN
from .coordinator import HomeframeConfigEntry, HomeframeCoordinator
from .entity import HomeframeFrameEntity, add_frame_entities
from .weather_warnings import HomeframeServerEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeframeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    add_frame_entities(
        entry,
        async_add_entities,
        lambda coordinator, screen_id: (HomeframeFramePaused(coordinator, screen_id),),
    )
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def add_rooms() -> None:
        rooms = coordinator.data.guest_stay or {}
        new = [room for room in rooms if room not in known]
        known.update(new)
        if new:
            async_add_entities(HomeframeGuestStaying(coordinator, room) for room in new)

    add_rooms()
    entry.async_on_unload(coordinator.async_add_listener(add_rooms))


class HomeframeFramePaused(HomeframeFrameEntity, SwitchEntity):
    """Whether the Frame's slideshow is paused."""

    _attr_translation_key = "paused"

    def __init__(self, coordinator: HomeframeCoordinator, screen_id: str) -> None:
        super().__init__(coordinator, screen_id, "paused")
        # What Homeframe answered the last command, shown until the next poll
        # (otherwise the switch would flick back for up to 30 seconds).
        self._optimistic: bool | None = None

    @property
    def is_on(self) -> bool:
        if self._optimistic is not None:
            return self._optimistic
        return bool(self.frame.get("paused"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, paused: bool) -> None:
        answer = await self._frame("pause" if paused else "resume")
        self._optimistic = bool(answer.get("paused", paused))
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    @callback
    def _handle_coordinator_update(self) -> None:
        # A poll is the server's word: it replaces the optimistic state.
        self._optimistic = None
        super()._handle_coordinator_update()


class HomeframeGuestStaying(HomeframeServerEntity, SwitchEntity):
    """Whether a guest is staying in a room (#410)."""

    _attr_translation_key = "guest_staying"

    def __init__(self, coordinator: HomeframeCoordinator, room: str) -> None:
        super().__init__(coordinator, f"guest_stay:{room}")
        self.room = room
        self._optimistic: bool | None = None
        self._attr_translation_placeholders = {"room": str(self._stay.get("name") or room)}

    @property
    def _stay(self) -> dict[str, Any]:
        return (self.coordinator.data.guest_stay or {}).get(self.room) or {}

    @property
    def available(self) -> bool:
        return super().available and self.room in (self.coordinator.data.guest_stay or {})

    @property
    def is_on(self) -> bool:
        if self._optimistic is not None:
            return self._optimistic
        return bool(self._stay.get("on"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"room": self.room, "until": self._stay.get("until")}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, on: bool) -> None:
        client = self.coordinator.config_entry.runtime_data.client
        try:
            answer = await client.guest_stay({"room": self.room, "on": on})
        except HomeframeError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._optimistic = bool(answer.get("on", on))
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._optimistic = None
        super()._handle_coordinator_update()
