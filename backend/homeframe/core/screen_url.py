"""The address a screen, a phone or a Pi should use to reach this server.

Pages and install lines tell a device where the server is, and the natural
answer is the address the admin's browser used. Inside Home Assistant (the
add-on's ingress) that is Home Assistant's own address plus a prefix only a
signed-in Home Assistant browser can use, so the answer there is the server's
own address on the home network instead (auth/ingress.py).
"""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Any

from starlette.requests import Request

from homeframe.auth.ingress import ingress_path


def lan_origin(port: int) -> str | None:
    """http://<the host's first LAN address>:<port>, or None when it has none."""
    from homeframe.announce import lan_addresses

    addresses = lan_addresses()
    return f"http://{addresses[0]}:{port}" if addresses else None


def screen_base(request: Request, ctx: Any) -> str:
    """Like `str(request.base_url)` (with its trailing slash), but never Home
    Assistant's ingress address."""
    if ingress_path(request.scope):
        origin = lan_origin(ctx.settings.port)
        if origin:
            return origin + "/"
    return str(request.base_url)


#: Docker puts it in every container: on its own network, its addresses are Docker's.
DOCKERENV = Path("/.dockerenv")


def is_loopback_name(host: str) -> bool:
    name = host.lower()
    if name in ("localhost", "localhost.localdomain") or name.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def network_addresses() -> list[str]:
    """This computer's addresses on the home network. In a container on
    Docker's own network its addresses are Docker's (172.16.0.0/12), which no
    screen can reach: none, then, and the admin asks for the address."""
    from homeframe.announce import lan_addresses

    try:
        addresses = lan_addresses()
    except Exception:  # noqa: BLE001 - no address known is said as such
        return []
    if DOCKERENV.exists():
        bridge = ipaddress.ip_network("172.16.0.0/12")
        addresses = [a for a in addresses if ipaddress.ip_address(a) not in bridge]
    return addresses


def screen_link_base(request: Request, ctx: Any) -> str:
    """`screen_base` for a link an admin makes for another device (a new token,
    an adopted tablet). Opened as localhost, or through a tunnel that ends
    there, the admin's own address is that other device itself (#415): this
    computer's address on the network then, where it can be told."""
    base = screen_base(request, ctx)
    if ingress_path(request.scope) or not is_loopback_name(request.url.hostname or ""):
        return base
    found = network_addresses()
    return f"http://{found[0]}:{ctx.settings.port}/" if found else base


def screen_host(request: Request, ctx: Any) -> str | None:
    """The host part of `screen_base`."""
    from urllib.parse import urlsplit

    return urlsplit(screen_base(request, ctx)).hostname
