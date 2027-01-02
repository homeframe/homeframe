package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** When the slideshow changes its picture (PhotoBeat.kt, #412): the walls' rules (frontend pages/frame-beat.js). */
class PhotoBeatTest {
    private val pace = 20_000L
    /** The moments of the next [times] changes, each picture taking [load] ms to come up. */
    private fun changes(beat: PhotoBeat, show: SaverShow, times: Int, from: Long = 0, clock: Long = 0, load: Long = 0): List<Long> {
        var now = from
        return List(times) {
            now += load
            now += beat.wait(now, now + clock, pace, show)
            now
        }
    }

    @Test fun aloneItKeepsItsPaceWhateverAPictureTakesToLoad() {
        assertEquals(listOf(20_000L, 40_000L, 60_000L), changes(PhotoBeat(0), SaverShow(), 3))
        assertEquals(listOf(20_000L, 40_000L, 60_000L), changes(PhotoBeat(0), SaverShow(), 3, load = 3_000))
    }

    @Test fun laterByMovesTheFirstChangeAndTheRestFollowIt() {
        assertEquals(listOf(25_000L, 45_000L, 65_000L), changes(PhotoBeat(0), SaverShow(offset_seconds = 5), 3, load = 1_000))
        // past the pace it only says where in it to stand, and a whole pace is none
        assertEquals(listOf(25_000L, 45_000L), changes(PhotoBeat(0), SaverShow(offset_seconds = 45), 2))
        assertEquals(20_000L, PhotoBeat(0).wait(0, 0, pace, SaverShow(offset_seconds = 20)))
    }

    @Test fun takingTurnsEachStandsAtItsOwnShareOfThePaceByTheServersClock() {
        val at = 1_700_000_000_000L
        val marks = (0 until 4).map { place ->
            val show = SaverShow(offset_seconds = 7, turn = PhotoTurn(place, 4))
            // started at a moment of its own, and its own clock is 3 s out
            val all = changes(PhotoBeat(place * 777L), show, 3, from = place * 777L, clock = at, load = 400)
            assertEquals(listOf(pace, pace), all.zipWithNext { a, b -> b - a })
            (all.last() + at) % pace
        }
        assertEquals(listOf(0L, 5_000L, 10_000L, 15_000L), marks)
        // alone in the turn: as alone
        assertEquals(pace, PhotoBeat(0).wait(0, at + 1, pace, SaverShow(turn = PhotoTurn(0, 1))))
    }

    @Test fun aPictureThatComesUpLateKeepsTheScreenForHalfAPaceAtLeast() {
        assertEquals(21_000L, PhotoBeat(0).wait(19_000, 0, pace))
        assertEquals(10_000L, PhotoBeat(0).wait(10_000, 0, pace))
    }

    @Test fun anOlderServersConfigSaysNothingOfIt() {
        val older = json.decodeFromString<SaverShow>("""{"no_repeats": true, "ordered": false, "whole": []}""")
        assertEquals(0, older.offset_seconds)
        assertFalse(older.turn != null)
        val now = json.decodeFromString<SaverShow>("""{"turn": {"place": 1, "of": 3}, "at_ms": 1700000000000}""")
        assertTrue(now.turn == PhotoTurn(1, 3) && now.at_ms == 1_700_000_000_000L)
    }
}
