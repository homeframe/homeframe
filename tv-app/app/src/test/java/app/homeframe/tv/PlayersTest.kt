package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class PlayersTest {
    @Test fun `Tunarr's playlists are HLS, the antenna's streams are not`() {
        assertTrue(Players.isHls("http://tunarr:8000/stream/channels/abc.m3u8"))
        assertTrue(Players.isHls("http://tunarr:8000/stream/channels/abc.M3U8?mode=hls_direct"))
        assertFalse(Players.isHls("http://tuner:5004/auto/v7.1"))
        assertFalse(Players.isHls("http://tunarr:8000/stream.ts?channel=abc&index=2"))
    }

    @Test fun `DTS soundtracks in a transport stream are read`() {
        // Media3's flag for stream type 0x82 (DTS as Blu-ray carries it); without it, no sound track
        assertEquals(androidx.media3.extractor.ts.DefaultTsPayloadReaderFactory.FLAG_ENABLE_HDMV_DTS_AUDIO_STREAMS,
            Players.TS_FLAGS and androidx.media3.extractor.ts.DefaultTsPayloadReaderFactory.FLAG_ENABLE_HDMV_DTS_AUDIO_STREAMS)
    }

    @Test fun `a picture with no sound it can play is said so`() {
        val v = androidx.media3.common.C.TRACK_TYPE_VIDEO; val a = androidx.media3.common.C.TRACK_TYPE_AUDIO
        assertFalse(Players.soundless(listOf(v to true, a to true)))
        assertTrue(Players.soundless(listOf(v to true)))                 // TrueHD: no sound track found
        assertTrue(Players.soundless(listOf(v to true, a to false)))     // AC-4 the TV can't decode
        assertFalse(Players.soundless(listOf(v to true, a to false, a to true)))
        assertFalse(Players.soundless(emptyList()))                      // nothing read yet
    }

    @Test fun `a player behind another screen lets go of its stream`() {
        // stopped once its screen can't be seen (the brief's clip, a camera grid behind a channel), back when it can
        assertEquals(false, Players.onScreen(androidx.lifecycle.Lifecycle.Event.ON_STOP))
        assertEquals(true, Players.onScreen(androidx.lifecycle.Lifecycle.Event.ON_START))
        // pausing alone keeps the buffer: a paused screen is still on screen (a dialog over it)
        assertEquals(null, Players.onScreen(androidx.lifecycle.Lifecycle.Event.ON_PAUSE))
        assertEquals(null, Players.onScreen(androidx.lifecycle.Lifecycle.Event.ON_RESUME))
        assertEquals(null, Players.onScreen(androidx.lifecycle.Lifecycle.Event.ON_DESTROY))
    }

    @Test fun `two players' buffers fit a small TV's app heap`() {
        // Media3's own video target is 2000 x 64 KB (131 MB): one 4K channel filled a 192 MB heap (#377).
        // A channel and a doorbell's picture over it, each at the cap, leave most of that heap free.
        assertTrue(2L * Players.BUFFER_BYTES <= 192L * 1024 * 1024 / 2)
        assertTrue(Players.BUFFER_BYTES < 2000 * androidx.media3.common.C.DEFAULT_BUFFER_SEGMENT_SIZE)
    }

    @Test fun `a player's buffer is a quarter of the app heap, within bounds`() {
        val mb = 1024 * 1024
        assertEquals(48 * mb, Players.bufferBytes(192))   // a Shield (3 GB): the full cap
        assertEquals(48 * mb, Players.bufferBytes(512))   // a big heap never holds more
        assertEquals(32 * mb, Players.bufferBytes(128))   // a 1-2 GB stick
        assertEquals(16 * mb, Players.bufferBytes(48))    // the floor: a few seconds of 4K still play
        assertEquals(Players.MIN_BUFFER_BYTES, Players.bufferBytes(0)) // heap unknown: the smallest
        // a channel and a picture over it, each at its cap, leave at least half of any heap the cap is under
        for (heap in listOf(64, 96, 128, 192, 256, 384, 512))
            assertTrue("heap $heap", 2L * Players.bufferBytes(heap) <= maxOf(heap.toLong() * mb / 2, 2L * Players.MIN_BUFFER_BYTES))
    }

    /**
     * Every player gets the capped load control (#377): a screen that set its own DefaultLoadControl
     * (the camera tiles did) or built an ExoPlayer itself went back to Media3's 128 MB video buffer.
     */
    @Test fun `every player is built through Players`() {
        val dir = listOf(File("src/main/java/app/homeframe/tv"), File("app/src/main/java/app/homeframe/tv")).first { it.isDirectory }
        val found = dir.listFiles { f -> f.name.endsWith(".kt") && f.name != "Players.kt" }!!.sortedBy { it.name }.flatMap { f ->
            f.readLines().mapIndexedNotNull { i, l ->
                if (l.contains("DefaultLoadControl") || l.contains("ExoPlayer.Builder(")) "${f.name}:${i + 1}" else null
            }
        }
        assertEquals("players not built through Players.builder / Players.loadControl", emptyList<String>(), found)
    }
}
