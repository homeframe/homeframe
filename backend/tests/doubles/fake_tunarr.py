"""A stand-in Tunarr over httpx.MockTransport, answering what a real Tunarr
2026.12 answered (fixtures/tunarr/recorded.json: a real server's channels and
guide, trimmed, every name and title made up)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

RECORDED = Path(__file__).resolve().parents[1] / "fixtures" / "tunarr" / "recorded.json"


def recorded() -> dict[str, Any]:
    return json.loads(RECORDED.read_text())


class FakeTunarr:
    """`down`: nothing answers; `not_tunarr`: something else answers."""

    def __init__(self) -> None:
        self.data = recorded()
        self.down = False
        self.not_tunarr = False
        self.asked: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url.path)
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        if self.not_tunarr:
            return httpx.Response(200, text="<html>a router</html>")
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json=self.data["version"])
        if path == "/api/channels":
            return httpx.Response(200, json=self.data["channels"])
        if path == "/api/guide/channels":
            assert "dateFrom" in request.url.params and "dateTo" in request.url.params
            return httpx.Response(200, json=self.data["guide"])
        return httpx.Response(404, json={"message": "not found"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
