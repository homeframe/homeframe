package app.homeframe.tablet

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** What a press of a favorite asks the server for (`POST /api/agent/personal/favorite`). */
enum class FavoriteAction(val wire: String) {
    TOGGLE("toggle"), ON("on"), OFF("off"), RUN("run");

    companion object {
        fun of(said: String?): FavoriteAction = entries.firstOrNull { it.wire == said } ?: TOGGLE
    }
}

/**
 * One of the favorites pinned in the app that may be used outside it (#400): on a widget, a
 * tile, a shortcut. The server says which (backend panels/favorites.py: never a door, never
 * what asks for a PIN, only what this person may use) and judges every press again. The
 * poll's `favorites` with `widgets=favorites`. The pure parts; Favorites.kt has the Android ones.
 */
data class FavoriteItem(
    val id: String,
    val name: String,
    val domain: String,
    /** Pressed to run (a scene, a script), not to turn on and off. */
    val runs: Boolean,
    val on: Boolean,
    val available: Boolean,
) {
    /**
     * What a tap asks for: the other way from how it is shown, said as on or off. A second
     * tap on a slow widget, or a call tried again at the server's other address, then
     * cannot undo the first.
     */
    val tap: FavoriteAction get() = if (runs) FavoriteAction.RUN else if (on) FavoriteAction.OFF else FavoriteAction.ON

    private fun toJson(): JsonObject = buildJsonObject {
        put("id", id); put("name", name); put("domain", domain)
        put("kind", if (runs) "run" else "toggle"); put("on", on); put("available", available)
    }

    companion object {
        fun from(e: JsonElement?): FavoriteItem? {
            val o = e as? JsonObject ?: return null
            val id = o.str("id")?.takeIf { "." in it } ?: return null
            val kind = o.str("kind")?.takeIf { it == "toggle" || it == "run" } ?: return null
            return FavoriteItem(id, o.str("name")?.trim()?.takeIf { it.isNotEmpty() } ?: id, o.str("domain").orEmpty(),
                kind == "run", o.bool("on") == true, o.bool("available") != false)
        }

        /** Null when the answer says nothing of them (an older server, or Home Assistant away): what was known stands. */
        fun parseAll(e: JsonElement?): List<FavoriteItem>? = (e as? JsonArray)?.mapNotNull { from(it) }

        fun writeAll(items: List<FavoriteItem>): String = buildJsonArray { items.forEach { add(it.toJson()) } }.toString()
    }
}

/** How many favorites fit on the widget, from the size the launcher gives it. */
data class FavoritesGrid(val columns: Int, val rows: Int) {
    companion object {
        private const val CELL_WIDTH = 76
        private const val CELL_HEIGHT = 48
        private const val MAX_COLUMNS = 4
        private const val MAX_ROWS = 4

        /** [fontScale]: larger text needs taller buttons. A size not known yet (0) is the widget's first. */
        fun of(widthDp: Int, heightDp: Int, fontScale: Float, count: Int): FavoritesGrid {
            val scale = fontScale.coerceAtLeast(1f)
            val columns = ((widthDp.takeIf { it > 0 } ?: 180) / (CELL_WIDTH * scale)).toInt().coerceIn(1, MAX_COLUMNS).coerceAtMost(maxOf(1, count))
            val rows = ((heightDp.takeIf { it > 0 } ?: 110) / (CELL_HEIGHT * scale)).toInt().coerceIn(1, MAX_ROWS)
            return FavoritesGrid(columns, rows.coerceAtMost(maxOf(1, (count + columns - 1) / columns)))
        }
    }
}

/** The launcher's shortcuts to favorites: ids of their own, so nothing else's is touched. */
object FavoriteShortcut {
    private const val PREFIX = "favorite:"
    /** On the icon's long press: launchers show about four there, and Quick add has the rest. */
    const val ON_ICON = 2

    fun id(entity: String): String = PREFIX + entity
    fun entity(id: String): String? = id.takeIf { it.startsWith(PREFIX) }?.removePrefix(PREFIX)
}
