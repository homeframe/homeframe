"""What a screen's menu offers of Mealie's, decided as the board is served.

Recipes and Meals are pages of Mealie's. A house that never connected one was
offered both on every screen, and each only said so. They are left off as the
board is served (api/panel_ws/hello.py `_board`), never written on it, so both
are there as soon as Mealie is connected (api/mealie.py reloads the screens).
A Mealie that is connected but not answering keeps them: the page says why.
"""

from __future__ import annotations

from typing import Any

#: The house menu's entries that need Mealie (frontend pages/window.js `menu_hide`).
MENU_ENTRIES = ("recipes", "meals")


def without_mealie(record: dict[str, Any]) -> dict[str, Any]:
    """The board with Mealie's entries left out of its house menu."""

    def widget(item: dict[str, Any]) -> dict[str, Any]:
        if item.get("type") != "window":
            return item
        config = item.get("config") or {}
        hidden = list(config.get("menu_hide") or [])
        hidden += [entry for entry in MENU_ENTRIES if entry not in hidden]
        return {**item, "config": {**config, "menu_hide": hidden}}

    return {
        **record,
        "pages": [
            {**page, "widgets": [widget(item) for item in page.get("widgets") or []]}
            for page in record.get("pages") or []
        ],
    }
