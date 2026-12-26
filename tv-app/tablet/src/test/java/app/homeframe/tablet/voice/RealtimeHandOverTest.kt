package app.homeframe.tablet.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class RealtimeHandOverTest {
    private class Page {
        val scripts = mutableListOf<String>()
        val answers = mutableListOf<(String?) -> Unit>()
        fun evaluate(js: String, done: (String?) -> Unit) { scripts += js; answers += done }
        /** The chunks of each push, as the page got them. */
        fun pushes() = scripts.filter { it.contains("__hfMic") }.map { s ->
            s.substringAfter("f([").substringBefore("])").split(',').filter { it.isNotEmpty() }.map { it.trim('\'') }
        }
    }

    private fun world(): Triple<Page, RealtimeHandOver, MutableList<Boolean>> {
        val page = Page()
        val ended = mutableListOf<Boolean>()
        var clock = 0L
        val talk = RealtimeHandOver(page::evaluate, { ended += it }, now = { clock }, encode = { "c${it.size}x${it[0]}" })
        clockSet = { clock = it }
        return Triple(page, talk, ended)
    }
    private var clockSet: (Long) -> Unit = {}

    private fun chunk(tag: Byte, size: Int = RealtimeHandOver.CHUNK_BYTES) = ByteArray(size) { tag }

    @Test
    fun tells_the_page_then_hands_in_whole_chunks_kept_until_it_listens() {
        val (page, talk, ended) = world()
        talk.begin()
        assertTrue(page.scripts[0].contains("homeframe-realtime") && page.scripts[0].contains("mic:'host'"))
        // Two halves make one chunk of the page's size.
        talk.audio(chunk(1, 1024))
        assertEquals(1, page.scripts.size)
        talk.audio(chunk(1, 1024))
        assertEquals(listOf(listOf("c2048x1")), page.pushes())
        // Not listening yet: one push at a time, and the next carries both.
        talk.audio(chunk(2))
        assertEquals(1, page.pushes().size)
        page.answers[1]("-1")
        assertEquals(listOf("c2048x1", "c2048x2"), page.pushes().last())
        talk.audio(chunk(3))
        assertEquals(2, page.pushes().size)
        // It listens: what it took is gone, the rest goes, and each new chunk once.
        page.answers.last()("1")
        assertEquals(listOf("c2048x3"), page.pushes().last())
        talk.audio(chunk(4))
        assertEquals(listOf("c2048x4"), page.pushes().last())
        talk.audio(chunk(5))
        assertEquals(listOf("c2048x5"), page.pushes().last())
        assertEquals(emptyList<Boolean>(), ended)
        // The page closed its microphone: the conversation is over, once.
        page.answers.last()("-1")
        page.answers[page.answers.size - 2]("-1")
        assertEquals(listOf(true), ended)
        talk.audio(chunk(6))
        assertEquals(listOf("c2048x5"), page.pushes().last())
    }

    @Test
    fun a_page_that_never_listens_gives_it_to_home_assistant() {
        val (page, talk, ended) = world()
        talk.begin()
        talk.audio(chunk(1))
        clockSet(RealtimeHandOver.GRACE_MS + 1)
        page.answers[1]("-1")
        assertEquals(listOf(false), ended)
    }

    @Test
    fun stopped_from_here_says_nothing_more() {
        val (page, talk, ended) = world()
        talk.begin()
        talk.stop()
        talk.audio(chunk(1))
        assertEquals(1, page.scripts.size)
        assertEquals(emptyList<Boolean>(), ended)
    }

    @Test
    fun the_push_script_is_plain_base64_for_the_page() {
        assertEquals("(function(){var f=window.__hfMic;return f?f(['QUJD','REVG']):-1})()",
            RealtimeHandOver.pushScript(listOf("QUJD", "REVG")))
    }

    @Test
    fun echo_cancelled_capture_for_the_conversation_only_and_the_page_is_told() {
        val page = Page()
        val capture = mutableListOf<Boolean>()
        val ended = mutableListOf<Boolean>()
        var clock = 0L
        val talk = RealtimeHandOver(page::evaluate, { ended += it }, now = { clock },
            capture = { capture += it }, aec = { true })
        talk.begin()
        assertEquals(listOf(true), capture)
        assertTrue(page.scripts[0].contains("mic:'host',aec:true"))
        // Nobody took it: the wake word's capture again, for Home Assistant's pipeline.
        talk.audio(chunk(1))
        clock = RealtimeHandOver.GRACE_MS + 1
        page.answers[1]("-1")
        assertEquals(listOf(false), ended)
        assertEquals(listOf(true, false), capture)
        talk.stop()
        assertEquals(false, capture.last())
    }

    @Test
    fun without_an_echo_canceller_the_page_hears_no_aec() {
        assertTrue(RealtimeHandOver.startScript(false).contains("aec:false"))
        val page = Page()
        val talk = RealtimeHandOver(page::evaluate, {}, aec = { error("no effects here") })
        talk.begin()
        assertTrue(page.scripts[0].contains("aec:false"))
    }

    @Test
    fun the_conversation_uses_voice_communication_capture() {
        assertEquals(android.media.MediaRecorder.AudioSource.VOICE_COMMUNICATION, MicCapture.source(true))
        assertEquals(android.media.MediaRecorder.AudioSource.VOICE_RECOGNITION, MicCapture.source(false))
    }
}
