"""Whether a page lets another site show it in a frame (#339, custom links).

A site says so in its response headers: `Content-Security-Policy:
frame-ancestors ...` (which wins when present) or the older
`X-Frame-Options: DENY | SAMEORIGIN`. A browser that is refused draws its own
error page inside the frame, and the page around it cannot tell (the frame is
another origin), so the screen asks the server, which reads the headers the
way the browser would and answers True (it may be shown), False (it refuses),
or None (it could not tell: the page is not reachable from the server, or
says something this does not understand). Nothing of the page is passed on:
only the answer (docs/help/custom-links.md).

Home Assistant itself sends `X-Frame-Options: SAMEORIGIN` unless its
`http: use_x_frame_options: false` is set, so an add-on's or a panel's page is
refused on a screen of another origin, and shown on one of the same origin.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import urlsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}
_HOST_SOURCE = re.compile(
    r"(?:(?P<scheme>[a-z][a-z0-9+.\-]*)://)?"
    r"(?P<host>\*|(?:\*\.)?[a-z0-9.\-]+)"
    r"(?::(?P<port>\d+|\*))?"
    r"(?P<path>/.*)?"
)
ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9._~\-\[\]:]{1,253}$")


def origin_of(url: str) -> tuple[str, str, int] | None:
    """(scheme, host, port) of an address, ports filled in; None when it has none."""
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port or _DEFAULT_PORTS.get(scheme)
    except ValueError:
        return None
    if scheme not in _DEFAULT_PORTS or not host or port is None:
        return None
    return scheme, host, port


def page_host(url: str) -> str | None:
    """The host an address names, as a browser's URL.host puts it: the
    hostname in lower case, and the port only when it is not the scheme's
    default. None when the address is not http or https or has no site."""
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if scheme not in _DEFAULT_PORTS or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    if port is not None and port != _DEFAULT_PORTS[scheme]:
        return f"{host}:{port}"
    return host


def host_listed(url: str, hosts: Iterable[str]) -> bool:
    """Whether the page's host matches an entry of the list (case-insensitive)."""
    host = page_host(url)
    if host is None:
        return False
    return any(entry.strip().lower() == host for entry in hosts if entry.strip())


def _source_matches(source: str, framer: tuple[str, str, int], page: tuple[str, str, int]) -> bool:
    """One frame-ancestors source against the framing origin (CSP3 §6.7.2, the
    parts a household meets: *, 'self', a scheme, a host with an optional
    scheme, port and leading wildcard)."""
    scheme, host, port = framer
    word = source.strip()
    lower = word.lower()
    if lower == "*":
        return scheme in ("http", "https")
    if lower == "'self'":
        return framer == page or (
            page[0] == "http" and scheme == "https" and framer[1:] == page[1:]
        )
    if lower.startswith("'"):
        return False
    if re.fullmatch(r"[a-z][a-z0-9+.\-]*:", lower):
        wanted = lower[:-1]
        return wanted == scheme or (wanted == "http" and scheme == "https")
    match = _HOST_SOURCE.fullmatch(lower)
    if not match:
        return False
    want_scheme = match.group("scheme")
    if want_scheme:
        if want_scheme != scheme and not (want_scheme == "http" and scheme == "https"):
            return False
    elif scheme != page[0] and not (page[0] == "http" and scheme == "https"):
        return False
    want_host = match.group("host")
    if want_host == "*":
        pass
    elif want_host.startswith("*."):
        if not host.endswith(want_host[1:]):
            return False
    elif want_host != host:
        return False
    want_port = match.group("port")
    if want_port == "*":
        return True
    if want_port:
        return int(want_port) == port
    # No port in the source: the framing page's own scheme's default port.
    return port == _DEFAULT_PORTS[scheme]


def _frame_ancestors(policies: Iterable[str]) -> list[list[str]]:
    """Each policy's frame-ancestors sources (one header may hold several
    policies, comma-separated)."""
    found: list[list[str]] = []
    for header in policies:
        for policy in header.split(","):
            for directive in policy.split(";"):
                words = directive.strip().split()
                if words and words[0].lower() == "frame-ancestors":
                    found.append(words[1:])
                    break
    return found


def may_frame(
    csp: Iterable[str], xfo: Iterable[str], page_url: str, framer_origin: str | None
) -> bool | None:
    """True when a page with these headers, at `page_url`, may be shown in a
    frame on `framer_origin`; False when it refuses; None when it cannot be
    told (no origin to compare a SAMEORIGIN or a host list with)."""
    page = origin_of(page_url)
    framer = origin_of(framer_origin) if framer_origin else None
    ancestors = _frame_ancestors(csp)
    if ancestors:
        for sources in ancestors:
            # No source, or 'none' alone: no page may frame it.
            if not sources or (len(sources) == 1 and sources[0].lower() == "'none'"):
                return False
            if framer is None or page is None:
                return None
            if not any(_source_matches(source, framer, page) for source in sources):
                return False
        return True
    values = [v.strip().lower() for header in xfo for v in header.split(",") if v.strip()]
    if "deny" in values:
        return False
    if "sameorigin" in values:
        if framer is None or page is None:
            return None
        return framer == page
    # ALLOW-FROM and anything else: today's browsers ignore it, and frame the page.
    return True
