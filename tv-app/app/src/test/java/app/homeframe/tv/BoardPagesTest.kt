package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** The room board's pages on the TV (#309), and the order of the home rows (#310). */
class BoardPagesTest {
    private val pages = listOf(
        BoardPage("Home", listOf(BoardTile("light.lamp", "Lamp"), BoardTile("cover.blinds"))),
        BoardPage("Movie night", listOf(BoardTile("scene.movie", ""), BoardTile("scene.movie", "Again"))),
    )

    @Test fun `a board of one page has no pages row`() {
        assertFalse(BoardPages.shown(emptyList()))
        assertFalse(BoardPages.shown(pages.take(1)))
        assertTrue(BoardPages.shown(pages))
    }

    @Test fun `a page's tiles, once each, with the board's names for them`() {
        assertEquals(listOf("light.lamp", "cover.blinds"), BoardPages.ids(BoardPages.page(pages, 0)))
        assertEquals(mapOf("light.lamp" to "Lamp"), BoardPages.labels(BoardPages.page(pages, 0)))
        assertEquals(listOf("scene.movie"), BoardPages.ids(BoardPages.page(pages, 1)))
        // out of range: kept in it
        assertEquals("Movie night", BoardPages.page(pages, 9)?.name)
        assertEquals("Home", BoardPages.page(pages, -1)?.name)
        assertEquals(null, BoardPages.page(emptyList(), 0))
    }

    @Test fun `the pages come in the tv's config`() {
        val cfg = json.decodeFromString(TvConfig.serializer(),
            """{"pages":[{"name":"Home","tiles":[{"entity":"light.lamp","label":"Lamp"}]},{"name":"Kids","tiles":[]}]}""")
        assertEquals(listOf("Home", "Kids"), cfg.pages.map { it.name })
        assertEquals("", json.decodeFromString(TvConfig.serializer(), "{}").clock_face)
    }

    @Test fun `the home rows keep each row once, the usual order after the picked ones`() {
        assertEquals(listOf("plex", "live_tv", "apps"), HomeRows.order(emptyList()))
        assertEquals(listOf("live_tv", "plex", "apps"), HomeRows.order(listOf("live_tv")))
        assertEquals(listOf("apps", "plex", "live_tv"), HomeRows.order(listOf("apps", "apps", "weather", "plex")))
    }
}
