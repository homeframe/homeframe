"""A stand-in Homedocs over httpx.MockTransport: one shared folder, answered as
Homedocs' share server does (its /api/share routes; every page made up)."""

from __future__ import annotations

from typing import Any

import httpx

TOKEN = "folder.signature"  # noqa: S105 - made up
LINK = f"http://homedocs.test:8098/s/{TOKEN}"


def _file(path: str, title: str) -> dict[str, Any]:
    return {"type": "file", "name": path.rsplit("/", 1)[-1], "path": path, "title": title}


class FakeHomedocs:
    """`down`: nothing answers; `other`: something else answers; `off`: the link
    was disabled."""

    def __init__(self) -> None:
        self.down = self.other = self.off = False
        self.asked: list[str] = []
        self.pages = {
            "guide/index.md":
                "---\ntitle: Welcome\n---\n# Welcome\n\nSee [the leaks](water-leaks).\n",
            "guide/water-leaks.md": "---\ntitle: Water leaks\n---\nTurn off the **main valve**.\n",
            "guide/rooms/index.md": "# Rooms\n",
            "guide/rooms/kitchen.md": "The [heating](../heating.md) is by the door.\n",
            "guide/heating.md": "Leave it alone.\n",
        }
        self.children: list[dict[str, Any]] = [
            {"type": "folder", "name": "rooms", "path": "guide/rooms", "title": "Rooms",
             "index": "guide/rooms/index.md",
             "children": [_file("guide/rooms/kitchen.md", "Kitchen")]},
            _file("guide/heating.md", "Heating"),
            _file("guide/water-leaks.md", "Water leaks"),
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        if self.down:
            raise httpx.ConnectError(f"refused {request.url}", request=request)
        if self.other:
            return httpx.Response(200, text="<html>a router</html>")
        base = f"/api/share/{TOKEN}"
        if self.off or not request.url.path.startswith(base):
            return httpx.Response(404, json={"error": "Not found"})
        if request.url.path == base:
            return httpx.Response(200, json={
                "type": "folder", "title": "Our house", "home": "guide/index.md",
                "folder": {"type": "folder", "name": "guide", "path": "guide",
                           "title": "Our house", "index": "guide/index.md",
                           "children": self.children}})
        path = request.url.params.get("path", "")
        if request.url.path == f"{base}/doc" and path in self.pages:
            return httpx.Response(200, json={
                "path": path, "title": path, "content": self.pages[path]})
        return httpx.Response(404, json={"error": "Not found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
