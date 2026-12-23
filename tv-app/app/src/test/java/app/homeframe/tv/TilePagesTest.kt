package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TilePagesTest {
    @Test fun sixOrFewerIsOnePageAsBefore() {
        assertEquals(1, TilePages.count(0))
        assertEquals(1, TilePages.count(6))
        assertEquals(2, TilePages.count(7))
        assertEquals(3, TilePages.count(13))
        assertNull(TilePages.turn(TilePages.Spot(0, 5), +1, 6))
    }

    @Test fun eachPageHoldsSixInOrder() {
        val tiles = (1..14).toList()
        assertEquals(listOf(1, 2, 3, 4, 5, 6), TilePages.slice(tiles, 0))
        assertEquals(listOf(13, 14), TilePages.slice(tiles, 2))
        assertEquals(listOf(13, 14), TilePages.slice(tiles, 9))
    }

    @Test fun pastTheEndOfAPageTurnsIt() {
        // Right off the sixth tile: the next page's first; Left off its first: back to the sixth.
        assertEquals(TilePages.Spot(1, 0), TilePages.turn(TilePages.Spot(0, 5), +1, 8))
        assertEquals(TilePages.Spot(0, 5), TilePages.turn(TilePages.Spot(1, 0), -1, 8))
        // Inside a page the focus moves as it always did.
        assertNull(TilePages.turn(TilePages.Spot(0, 2), +1, 8))
        assertNull(TilePages.turn(TilePages.Spot(1, 1), -1, 8))
        // Past the last page, before the first: out of the row, not round again.
        assertNull(TilePages.turn(TilePages.Spot(1, 1), +1, 8))
        assertNull(TilePages.turn(TilePages.Spot(0, 0), -1, 8))
    }
}
