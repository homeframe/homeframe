"""The house guide as the TVs read it: its pages, and one page at a time.

Read when a TV asks, never on a clock: a guide changes a few times a year.
What was read is kept, so a TV that asks again within FRESH_SECONDS costs
nothing, and a page read before is still there when Homedocs is not
answering. A guide matters most when something in the house has gone wrong.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from homeframe.core.logging import get_logger
from homeframe.ha.config import CONFIG_COLLECTION, HA_SCHEMA_VERSION
from homeframe.house_guide.client import HomedocsClient, HomedocsError
from homeframe.house_guide.config import GuideConfigStore, GuideConnection
from homeframe.house_guide.pages import read_page

log = get_logger(__name__)

#: How long what was read is served without asking again: an edit shows within a minute.
FRESH_SECONDS = 60.0
#: After a failed read, how long the kept copy is served before asking again.
RETRY_SECONDS = 15.0
MAX_PAGES = 200


def pages_in(shared: dict[str, Any]) -> list[dict[str, Any]]:
    """`[{id, title, depth}]`: the shared pages in Homedocs' own order, a
    folder's first page standing for the folder and the rest under it."""
    out: list[dict[str, Any]] = []

    def add(path: Any, title: Any, depth: int) -> None:
        if isinstance(path, str) and path and len(out) < MAX_PAGES:
            out.append({"id": path, "title": str(title or path)[:120], "depth": min(depth, 3)})

    def walk(children: Any, depth: int) -> None:
        for node in children if isinstance(children, list) else []:
            if not isinstance(node, dict):
                continue
            if node.get("type") == "folder":
                index = node.get("index")
                add(index, node.get("title"), depth)
                walk(node.get("children"), depth + 1 if index else depth)
            else:
                add(node.get("path"), node.get("title"), depth)

    folder = shared.get("folder")
    if isinstance(folder, dict):
        add(folder.get("index"), folder.get("title"), 0)
        walk(folder.get("children"), 0)
    else:
        add(shared.get("home"), shared.get("title"), 0)
    return out


class GuideService:
    def __init__(self, config: GuideConfigStore, client: HomedocsClient | None = None,
                 clock: Any = time.monotonic) -> None:
        self.config = config
        self.client = client or HomedocsClient()
        self._clock = clock
        self.forget()

    def forget(self) -> None:
        """Drop what was read (the connection changed)."""
        self._pages: list[dict[str, Any]] = []
        self._title = ""
        self._until = 0.0
        self._texts: dict[str, tuple[str, float]] = {}
        self.error = ""

    @property
    def has_read(self) -> bool:
        return bool(self._pages)

    def _connection(self) -> GuideConnection:
        found = self.config.get()
        if found is None:
            raise HomedocsError("No house guide is connected")
        return found

    async def contents(self, *, fresh: bool = False) -> dict[str, Any]:
        """`{title, pages}`; the copy kept when Homedocs is not answering."""
        conn = self._connection()
        if not fresh and self._pages and self._clock() < self._until:
            return {"title": self._title, "pages": self._pages}
        try:
            shared = await self.client.share(conn)
            pages = pages_in(shared)
        except HomedocsError as exc:
            if self.config.get() == conn:
                self.error = str(exc)
            log.info("house_guide_read_failed", error=str(exc))
            if fresh or not self._pages:
                raise
            self._until = self._clock() + RETRY_SECONDS
            return {"title": self._title, "pages": self._pages}
        title = str(shared.get("title") or "")[:120]
        if self.config.get() == conn:  # not changed in the admin meanwhile
            self._pages, self._title, self.error = pages, title, ""
            self._until = self._clock() + FRESH_SECONDS
        return {"title": title, "pages": pages}

    async def page(self, page_id: str) -> dict[str, Any]:
        """`{id, title, blocks, links}` of one of the guide's own pages."""
        conn = self._connection()
        pages = (await self.contents())["pages"]
        entry = next((p for p in pages if p["id"] == page_id), None)
        if entry is None:
            raise HomedocsError("That page is not in the guide any more")
        text, until = self._texts.get(page_id, (None, 0.0))
        if text is None or self._clock() >= until:
            try:
                text = await self.client.page(conn, page_id)
                until = self._clock() + FRESH_SECONDS
            except HomedocsError as exc:
                log.info("house_guide_page_failed", error=str(exc))
                if text is None:
                    raise
                until = self._clock() + RETRY_SECONDS
            if self.config.get() == conn:
                self._texts[page_id] = (text, until)
        titles = {p["id"]: p["title"] for p in pages}
        # Off the event loop: a big page takes a moment, and every screen is served from it.
        blocks, links = await asyncio.to_thread(read_page, text, page_id, set(titles))
        return {"id": page_id, "title": entry["title"], "blocks": blocks, "links": links}


def guide_of(ctx: Any) -> GuideService:
    """The one reader per context, made on first use (as tunarr/service.py's)."""
    service = getattr(ctx, "_house_guide", None)
    if service is None:
        service = GuideService(GuideConfigStore(
            ctx.store.collection(CONFIG_COLLECTION, current_version=HA_SCHEMA_VERSION),
            ctx.secrets,
        ))
        ctx._house_guide = service  # noqa: SLF001
    return service
