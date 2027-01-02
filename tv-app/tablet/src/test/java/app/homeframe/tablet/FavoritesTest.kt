package app.homeframe.tablet

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The favorites outside the app (#400, FavoritesLogic.kt). */
class FavoritesTest {
    private fun parse(text: String) = FavoriteItem.parseAll(Json.parseToJsonElement(text))

    private val said = """[
        {"id":"light.kitchen","name":"Kitchen","domain":"light","kind":"toggle","on":true,"available":true},
        {"id":"scene.movie","name":"Movie night","domain":"scene","kind":"run","on":false,"available":true},
        {"id":"switch.fan","name":" ","domain":"switch","kind":"toggle","on":false,"available":false},
        {"id":"lock.front","name":"Front","domain":"lock","kind":"unlock"},
        {"name":"no id","kind":"toggle"}, "junk"]"""

    @Test fun `the favorites are what the server says and survive being kept`() {
        val items = parse(said)!!
        assertEquals(listOf("light.kitchen", "scene.movie", "switch.fan"), items.map { it.id })
        assertEquals("a name that is blank is its id", "switch.fan", items[2].name)
        assertTrue(items[1].runs && !items[2].available)
        assertEquals(items, parse(FavoriteItem.writeAll(items)))
    }

    @Test fun `an answer that says nothing of favorites is not no favorites`() {
        assertNull(FavoriteItem.parseAll(null))
        assertEquals(emptyList<FavoriteItem>(), parse("[]"))
    }

    @Test fun `a tap says on or off, so a second one cannot undo it`() {
        val items = parse(said)!!
        assertEquals(listOf(FavoriteAction.OFF, FavoriteAction.RUN, FavoriteAction.ON), items.map { it.tap })
        assertEquals(FavoriteAction.RUN, FavoriteAction.of("run"))
        assertEquals(FavoriteAction.TOGGLE, FavoriteAction.of(null))
    }

    @Test fun `the widget shows as many as fit, with larger text fewer`() {
        assertEquals(FavoritesGrid(2, 2), FavoritesGrid.of(168, 98, 1f, 8))
        assertEquals(FavoritesGrid(4, 2), FavoritesGrid.of(330, 200, 1f, 8))
        assertEquals(FavoritesGrid(2, 2), FavoritesGrid.of(330, 200, 2f, 8))
        assertEquals("no empty rows or columns", FavoritesGrid(3, 1), FavoritesGrid.of(330, 280, 1f, 3))
        assertEquals("the smallest still has one", FavoritesGrid(1, 1), FavoritesGrid.of(40, 40, 1f, 8))
        assertEquals("a size not known yet", FavoritesGrid(2, 2), FavoritesGrid.of(0, 0, 1f, 8))
    }

    @Test fun `a favorite's shortcut is told from the app's others`() {
        assertEquals("light.kitchen", FavoriteShortcut.entity(FavoriteShortcut.id("light.kitchen")))
        assertNull(FavoriteShortcut.entity("pin_photo"))
    }
}
