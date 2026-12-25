package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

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

    @Test fun `the plain build has no FFmpeg decoder, and says so`() {
        // unit tests run the default build (no -PffmpegAudio=true)
        assertFalse(Players.softwareAudio)
    }

    @Test fun `a picture with no sound it can play is said so`() {
        val v = androidx.media3.common.C.TRACK_TYPE_VIDEO; val a = androidx.media3.common.C.TRACK_TYPE_AUDIO
        assertFalse(Players.soundless(listOf(v to true, a to true)))
        assertTrue(Players.soundless(listOf(v to true)))                 // TrueHD: no sound track found
        assertTrue(Players.soundless(listOf(v to true, a to false)))     // AC-4 the TV can't decode
        assertFalse(Players.soundless(listOf(v to true, a to false, a to true)))
        assertFalse(Players.soundless(emptyList()))                      // nothing read yet
    }
}
