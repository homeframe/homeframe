package app.homeframe.tv

import android.os.SystemClock

/**
 * When the slideshow changes its picture (#412), as the walls and Frames do
 * (frontend pages/frame-beat.js, core/photo-pace.js).
 *
 * The changes stand on a fixed beat, one every interval, rather than one interval after the
 * last picture was up, so the time each takes to load does not add up:
 *  - alone: the beat starts with the slideshow; with "Change its photos later by"
 *    ([SaverShow.offset_seconds]) the first change comes that much later, and the rest follow.
 *    One past the interval only says where in it to stand: 45 s at 30 s a photo is 15 s;
 *  - taking turns with the room's other photo screens ([SaverShow.turn]): the beat is the
 *    server's clock, and each screen stands at its own equal share of the interval.
 *
 * A picture that came up between beats keeps the screen for at least half an interval, and the
 * one after it is on the beat again.
 *
 * No Android here, so it is tested as it is (PhotoBeatTest).
 */
class PhotoBeat(private val startMs: Long) {
    /** Ms from [nowMs] (the clock [startMs] is on) to the next change, for pictures that show [interval] ms. */
    fun wait(nowMs: Long, serverMs: Long, interval: Long, show: SaverShow = SaverShow()): Long {
        val lead = (show.offset_seconds.coerceAtLeast(0) * 1000L) % interval
        val turn = show.turn?.takeIf { it.of > 1 }
        // how long since the beat's first stroke; negative while it is ahead
        val since = if (turn != null) serverMs - interval * turn.place / turn.of else nowMs - startMs - lead
        val left = if (since < 0) interval - since else interval - since % interval
        return if (left < interval / 2) left + interval else left
    }
}

/**
 * The server's clock, as its last config said it ([SaverShow.at_ms]), kept against the time since
 * the TV started, so the TV's own clock being wrong, or set, does not move it. Nothing is asked for.
 */
object PhotoClock {
    @Volatile private var zero: Long? = null

    /** A config straight from the server (never the one kept on the TV: its time is old). */
    fun note(show: SaverShow) {
        if (show.at_ms > 0) zero = show.at_ms - SystemClock.elapsedRealtime()
    }

    /** The server's time; this TV's own until it is known. */
    fun serverMs(): Long = zero?.let { it + SystemClock.elapsedRealtime() } ?: System.currentTimeMillis()
}
