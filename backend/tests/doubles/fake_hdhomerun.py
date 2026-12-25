"""A stand-in HDHomeRun and SiliconDust's guide over httpx.MockTransport,
answering what a real FLEX 4K answered (fixtures/hdhomerun/recorded.json: its
discover, lineup, status and guide, trimmed to 11 channels; call signs,
titles, the address, DeviceID and DeviceAuth made up)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import httpx

RECORDED = Path(__file__).resolve().parents[1] / "fixtures" / "hdhomerun" / "recorded.json"
#: The address the recorded tuner answers at (its lineup's stream URLs name it too).
ADDRESS = "http://192.0.2.20"


def recorded() -> dict[str, Any]:
    return json.loads(RECORDED.read_text())


class FakeHdhomerun:
    """`down`: the tuner does not answer; `not_tuner`: something else answers;
    `guide_down`: SiliconDust's guide does not answer; `busy`: tuners in use."""

    def __init__(self) -> None:
        self.data = recorded()
        self.down = False
        self.not_tuner = False
        self.guide_down = False
        self.busy = 0
        self.asked: list[str] = []
        self.guide_keys: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.asked.append(f"{host}{path}")
        if host == "api.hdhomerun.com":
            if path == "/discover":
                return httpx.Response(200, json=[{
                    "DeviceID": self.data["discover"]["DeviceID"], "LocalIP": "192.0.2.20",
                    "BaseURL": ADDRESS, "DiscoverURL": f"{ADDRESS}/discover.json",
                    "LineupURL": f"{ADDRESS}/lineup.json",
                }])
            if path == "/api/guide":
                if self.guide_down:
                    raise httpx.ConnectError(f"refused {request.url}", request=request)
                key = request.url.params.get("DeviceAuth", "")
                self.guide_keys.append(key)
                if key != self.data["discover"]["DeviceAuth"]:
                    return httpx.Response(403, json={"error": "bad auth"})
                return httpx.Response(200, json=self.data["guide"])
            return httpx.Response(404)
        if host != "192.0.2.20" or self.down:
            raise httpx.ConnectError("refused", request=request)
        if self.not_tuner:
            return httpx.Response(200, text="<html>a router</html>")
        if path == "/discover.json":
            return httpx.Response(200, json=self.data["discover"])
        if path == "/lineup.json":
            return httpx.Response(200, json=self.data["lineup"])
        if path == "/status.json":
            status = copy.deepcopy(self.data["status"])
            for tuner in status[: self.busy]:
                tuner.update({"VctNumber": "7.1", "VctName": "KCCC", "Frequency": 503000000})
            return httpx.Response(200, json=status)
        if path.startswith("/lineup.post") or "scan" in path:
            raise AssertionError("Homeframe must never start a channel scan")
        return httpx.Response(404, text="not found")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)
