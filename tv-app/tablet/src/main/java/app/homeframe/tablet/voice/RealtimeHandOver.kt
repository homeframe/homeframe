package app.homeframe.tablet.voice

import java.util.Base64

/**
 * Realtime voice on the tablet and phone app (#241, docs/REALTIME-VOICE.md): the wake word's
 * conversation given to the page instead of Home Assistant's pipeline, as a wall screen does.
 *
 * The page runs the conversation (frontend runtime/realtime-voice.js): it opens the server's
 * realtime session, plays the answer and decides when someone talks over it. A WebView
 * loading the server over plain http has no `getUserMedia` (not a secure context), so the
 * microphone is the satellite's own, already open for the wake word: its 16 kHz mono PCM16 is
 * pushed into the page (`window.__hfMic`, a list of base64 chunks of [CHUNK_BYTES], the
 * page's own chunk size). The answer the page plays.
 *
 * - [begin] tells the page (`homeframe-realtime`, `mic: 'host'`, and `aec`: whether this
 *   sound is echo-canceled) and asks for echo-canceled capture for the conversation
 *   ([capture], [AudioRecordMicrophone.conversation]); its end gives the wake word's back.
 *   The page decides from `aec` whether the person can talk over the answer (mic-gate.js,
 *   #328): without it, the page waits for its answer to finish.
 * - Until the page takes the first chunks (its module loads), they are kept, at most
 *   [MAX_EARLY], and sent again with the next; one call at a time.
 * - The page says `1` while it listens. Once it took some, anything else is the end of the
 *   conversation: [ended] with `true`. A page that never takes any within [GRACE_MS] (no
 *   page, an older page) is [ended] with `false`, and Home Assistant's pipeline answers.
 * - [LIMIT_MS] at most, whatever the page says.
 */
class RealtimeHandOver(
    /** A script in the page, its result as evaluateJavascript gives it; on any thread. */
    private val evaluate: (String, (String?) -> Unit) -> Unit,
    private val ended: (accepted: Boolean) -> Unit,
    private val now: () -> Long = { System.currentTimeMillis() },
    private val encode: (ByteArray) -> String = { Base64.getEncoder().encodeToString(it) },
    /** Echo-cancelled capture on (the conversation) or off (the wake word's again). */
    private val capture: (Boolean) -> Unit = {},
    /** Whether that capture is echo-canceled on this device. */
    private val aec: () -> Boolean = { false },
) : HandOver {
    private val lock = Any()
    private var startedAt = 0L
    private var partial = ByteArray(0)
    private val queue = ArrayDeque<String>()
    private var inFlight = false
    private var accepted = false
    private var done = false

    override fun begin() {
        synchronized(lock) { startedAt = now() }
        capture(true)
        evaluate(startScript(runCatching(aec).getOrDefault(false))) { }
    }

    override fun audio(pcm: ByteArray) {
        synchronized(lock) {
            if (done) return
            if (now() - startedAt > LIMIT_MS) return finish(true)
            var data = partial + pcm
            while (data.size >= CHUNK_BYTES) {
                queue.addLast(encode(data.copyOfRange(0, CHUNK_BYTES)))
                data = data.copyOfRange(CHUNK_BYTES, data.size)
            }
            partial = data
            if (!accepted) while (queue.size > MAX_EARLY) queue.removeFirst()
            if (!accepted && queue.isNotEmpty() && now() - startedAt > GRACE_MS && !inFlight) return finish(false)
        }
        pump()
    }

    override fun stop() {
        synchronized(lock) { done = true; queue.clear() }
        capture(false)
    }

    private fun pump() {
        val sent: List<String>
        synchronized(lock) {
            if (done || queue.isEmpty() || (inFlight && !accepted)) return
            sent = queue.toList()
            // Once the page listens, each chunk goes once; before, they wait for its yes.
            if (accepted) queue.clear()
            inFlight = true
        }
        evaluate(pushScript(sent)) { result -> heard(result, sent.size) }
    }

    private fun heard(result: String?, count: Int) {
        synchronized(lock) {
            inFlight = false
            if (done) return
            if (result?.trim() == "1") {
                if (!accepted) repeat(count.coerceAtMost(queue.size)) { queue.removeFirst() }
                accepted = true
            } else if (accepted) {
                return finish(true)
            } else if (now() - startedAt > GRACE_MS) {
                return finish(false)
            }
        }
        pump()
    }

    /** Under [lock]. */
    private fun finish(took: Boolean) {
        if (done) return
        done = true
        queue.clear()
        capture(false)
        VLog.i(if (took) "realtime conversation ended" else "the page did not take the conversation")
        ended(took)
    }

    companion object {
        /** 1024 samples of 16-bit sound: 64 ms, the page's microphone chunk (intercom-audio.js). */
        const val CHUNK_BYTES = 2048
        /** About 4 s, the page's own early buffer (realtime-voice.js `EARLY_CHUNKS`). */
        const val MAX_EARLY = 64
        /** How long the page may take to start listening. */
        const val GRACE_MS = 4_000L
        /** No conversation lasts longer than this here. */
        const val LIMIT_MS = 5 * 60_000L

        fun startScript(aec: Boolean): String =
            "(function(){window.dispatchEvent(new CustomEvent('homeframe-realtime'," +
                "{detail:{action:'start',source:'tablet',mic:'host',aec:$aec}}));return 1})()"

        /** The chunks, base64 (no quotes or backslashes in it), to the page's `__hfMic`. */
        fun pushScript(chunks: List<String>): String =
            "(function(){var f=window.__hfMic;return f?f([" +
                chunks.joinToString(",") { "'$it'" } + "]):-1})()"
    }
}
