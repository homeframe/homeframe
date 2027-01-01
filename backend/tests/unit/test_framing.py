"""Whether a page lets another site frame it (#339, core/framing.py): read from
its headers the way a browser reads them."""

from __future__ import annotations

import pytest

from homeframe.core.framing import host_listed, may_frame, origin_of, page_host

PAGE = "http://homeassistant.local:8123/dartnest"
SCREEN = "http://homeframe.local:8080"
SAME = "http://homeassistant.local:8123"


def test_no_header_frames() -> None:
    assert may_frame([], [], PAGE, SCREEN) is True


@pytest.mark.parametrize(
    ("xfo", "origin", "expected"),
    [
        (["DENY"], SCREEN, False),
        (["deny"], SAME, False),
        # Home Assistant's own default: only a page of the same origin.
        (["SAMEORIGIN"], SCREEN, False),
        (["SAMEORIGIN"], SAME, True),
        (["SAMEORIGIN"], None, None),
        # Browsers ignore ALLOW-FROM and anything they do not know: shown.
        (["ALLOW-FROM http://homeframe.local:8080"], SCREEN, True),
        (["nonsense"], SCREEN, True),
    ],
)
def test_x_frame_options(xfo: list[str], origin: str | None, expected: bool | None) -> None:
    assert may_frame([], xfo, PAGE, origin) is expected


@pytest.mark.parametrize(
    ("csp", "expected"),
    [
        (["frame-ancestors 'none'"], False),
        (["frame-ancestors"], False),
        (["default-src 'self'; frame-ancestors 'self'"], False),
        (["frame-ancestors *"], True),
        (["frame-ancestors http:"], True),
        (["frame-ancestors https:"], False),
        (["frame-ancestors 'self' http://homeframe.local:8080"], True),
        (["frame-ancestors homeframe.local:8080"], True),
        (["frame-ancestors homeframe.local"], False),
        (["frame-ancestors http://*.local:8080"], True),
        (["frame-ancestors http://homeframe.local:*"], True),
        (["frame-ancestors https://homeframe.local:8080"], False),
        # Two policies: each must let it through.
        (["frame-ancestors *", "frame-ancestors 'self'"], False),
        (["frame-ancestors *, frame-ancestors http://homeframe.local:8080"], True),
        # Only scripts restricted: frame-ancestors absent, nothing said.
        (["script-src 'self'"], True),
    ],
)
def test_frame_ancestors(csp: list[str], expected: bool) -> None:
    assert may_frame(csp, [], PAGE, SCREEN) is expected


def test_frame_ancestors_wins_over_x_frame_options() -> None:
    assert may_frame(["frame-ancestors *"], ["DENY"], PAGE, SCREEN) is True
    assert may_frame(["frame-ancestors 'none'"], [], PAGE, SAME) is False


def test_self_is_the_pages_own_origin() -> None:
    assert may_frame(["frame-ancestors 'self'"], [], PAGE, SAME) is True
    # The default port is the scheme's.
    assert (
        may_frame(
            ["frame-ancestors 'self'"], [], "https://example.com/a", "https://example.com:443"
        )
        is True
    )


def test_an_unknown_screen_origin_cannot_be_told() -> None:
    assert may_frame(["frame-ancestors 'self'"], [], PAGE, None) is None


def test_origins() -> None:
    assert origin_of("https://example.com/x") == ("https", "example.com", 443)
    assert origin_of("http://Example.com:8123") == ("http", "example.com", 8123)
    assert origin_of("javascript:alert(1)") is None
    assert origin_of("http://bad:port") is None


def test_page_host_is_the_browsers_host() -> None:
    assert page_host("https://Example.com/a") == "example.com"
    # The default port is left out, as URL.host does.
    assert page_host("https://example.com:443/a") == "example.com"
    assert page_host("http://example.com:80/a") == "example.com"
    assert page_host("https://example.com:8443/a") == "example.com:8443"
    assert page_host("javascript:alert(1)") is None
    assert page_host("http://bad:port") is None


def test_host_listed_compares_the_host_case_insensitively() -> None:
    hosts = ["Example.com", " weather.example:8443 ", ""]
    assert host_listed("https://example.com/a", hosts) is True
    assert host_listed("https://weather.example:8443/a", hosts) is True
    # A different port or a subdomain is another host, and an empty list or a
    # URL's default port never matches a port entry.
    assert host_listed("https://weather.example/a", hosts) is False
    assert host_listed("https://weather.example:8443/a", ["weather.example"]) is False
    assert host_listed("https://example.com/a", ["example.com:443"]) is False
    assert host_listed("https://sub.example.com/a", hosts) is False
    assert host_listed("https://example.com/a", []) is False
