package app.homeframe.tv

import java.time.LocalDate

/*
 * The count behind TV time for kids (#344, #364), with no Android in it: KidTime.kt hands it the
 * clocks and the app in front every 1.5 s and does what it says. Three things make it exact:
 *
 * - The TV's own date and time are never believed while it runs. Seconds are counted on the clock
 *   that only moves forward, and bedtime and the day are the server's, carried on from its last
 *   message: changing the TV's clock in Settings neither adds time nor moves bedtime.
 * - What is sent is kept until the server says it has it, and sent again after a lost connection
 *   under the same id, so a minute is counted once: never lost, never twice.
 * - "Who's watching?" is asked here first and told to the server when it can be: a TV that wakes
 *   before its Wi-Fi does never goes on as yesterday's grown-up.
 */

/** This TV's clocks at one moment, ms: since it started with and without deep sleep, the date
 *  and time it shows, and which start this is (Android's boot count). */
data class KidNow(val elapsed: Long, val uptime: Long, val wall: Long, val boot: Int = 0)

/** What one look means for the Android side. */
data class KidStep(
    val verdict: KidVerdict,
    /** "Who's watching?" starts again now (told to the server by [KidTimeCount.owed]). */
    val asked: Boolean = false,
    /** The heads-up is due, with this many seconds left. */
    val warnS: Long? = null,
)

class KidTimeCount(private val newId: () -> String = { java.util.UUID.randomUUID().toString().take(12) }) {
    var info: KidTimeInfo? = null
        private set
    /** Time counted and not sent yet, in ms by the server's day. */
    private var unreported: Map<String, Long> = emptyMap()
    /** Sent, with no answer yet; and answered, but not in the block on hand yet. */
    private var sent: List<KidReport> = emptyList()
    private var taken: List<KidReport> = emptyList()
    /** Which of [sent] went out on the connection open now. */
    private val onWire = mutableSetOf<String>()
    /** Nobody is watching since here, and the server hasn't said it knows. */
    private var asking = false
    /** A kid picked while the server was away, not told yet. */
    private var picked = ""
    private var warned = ""
    private var day = ""
    private var last: KidSeen? = null
    private var anchor: KidAnchor? = null
    private var skewMs = 0L
    private var seenMs = 0L
    private var darkSince: Long? = null
    private var lastReport: Long? = null

    // --- kept across a restart ------------------------------------------------------------

    fun restore(s: KidTimeSaved) {
        info = s.info?.takeIf { it.on }
        unreported = s.unreported
        sent = s.sent
        // an older build kept only how many seconds were waiting for an answer
        taken = s.taken + if (s.unconfirmed_s > 0 && s.info != null) listOf(KidReport("", s.info.viewer, s.info.day, s.unconfirmed_s)) else emptyList()
        asking = s.asking; picked = s.picked; warned = s.warned; day = s.day
        last = s.last; anchor = s.anchor; skewMs = s.skew_ms; seenMs = s.seen_ms
    }

    fun saved() = KidTimeSaved(info, unreported, 0, skewMs, sent, taken, asking, picked, warned, day, last, anchor, seenMs)

    // --- the server's time ----------------------------------------------------------------

    /**
     * The server's time now: its last stamp, and what has passed since on the clock nobody can
     * set. After a restart of the TV with no server yet there is only the TV's own clock, as far
     * off as it was last seen to be, and never earlier than the time already reached.
     */
    fun serverNow(now: KidNow): Long {
        anchor?.let { if (it.boot == now.boot && now.elapsed >= it.elapsed) return it.server + now.elapsed - it.elapsed }
        val guess = maxOf(KidTimeLogic.serverNow(now.wall, skewMs), seenMs)
        anchor = KidAnchor(guess, now.elapsed, now.boot)
        return guess
    }

    /** The server's day now: the block's, moved on past the midnight it named. */
    fun today(now: KidNow): String = KidTimeLogic.dayAt(info, serverNow(now))

    // --- what the server says -------------------------------------------------------------

    /** A `kid_time` block; [live]: straight from the server, so its stamp sets the time. */
    fun onBlock(next: KidTimeInfo?, now: KidNow, live: Boolean) {
        if (live && next != null && next.at_ms > 0) {
            skewMs = KidTimeLogic.skew(next, now.wall)
            anchor = KidAnchor(next.at_ms, now.elapsed, now.boot)
            seenMs = next.at_ms
        }
        val block = next?.takeIf { it.on }
        if (block == null) {      // this TV doesn't ask (any more)
            info = null; unreported = emptyMap(); sent = emptyList(); taken = emptyList()
            asking = false; picked = ""; onWire.clear()
            return
        }
        val before = info
        // Who's watching was decided here and the server hasn't heard: its older answer waits
        val viewer = if (asking || picked.isNotEmpty()) before?.viewer.orEmpty() else block.viewer
        if (before != null && before.viewer != viewer) close(before)
        if (live) taken = emptyList()          // counted in it
        info = block.copy(viewer = viewer)
    }

    /** The server's answer to a request: [id] is a report's. */
    fun onResult(op: String, id: String, ok: Boolean, code: String) {
        when (op) {
            "used" -> sent.firstOrNull { it.id == id }?.let { r ->
                if (!ok && code == "failed") return        // its own trouble: sent again on the next connection
                sent = sent - r
                if (ok) taken = taken + r
            }
            "ask" -> if (ok || code != "failed") asking = false
            "viewer" -> if (ok) { asking = false; picked = "" }
                else if (picked.isNotEmpty() && code != "failed") {     // it wants a PIN now: picked again, with it
                    info?.let { close(it); info = it.copy(viewer = "") }
                    picked = ""; asking = true
                }
        }
    }

    // --- who is watching ------------------------------------------------------------------

    /** Nobody, until somebody is picked. */
    fun ask() {
        val i = info ?: return
        close(i)
        info = i.copy(viewer = "")
        asking = true; picked = ""; warned = ""
    }

    /** A kid picked with the server away: only one with no PIN, which nobody here could check. */
    fun pickAway(person: String): Boolean {
        val i = info ?: return false
        val kid = KidTimeLogic.kid(i, person) ?: return false
        if (kid.pin && person != i.viewer) return false
        if (i.viewer != person) close(i)
        info = i.copy(viewer = person)
        picked = person
        return true
    }

    // --- one look -------------------------------------------------------------------------

    /**
     * The TV now: [app] in front, [awake], and its [display] ("on", "off", "" for no telling).
     * [connected]: the server can be asked (Settings stays open to fix the network when it can't).
     */
    fun look(now: KidNow, app: String, awake: Boolean, ownPkg: String, display: String = "", connected: Boolean = true): KidStep {
        val before = last
        last = KidSeen(now.elapsed, now.uptime, now.boot, awake, app)
        val serverMs = serverNow(now)
        seenMs = maxOf(seenMs, serverMs)
        val today = today(now)
        val sameStart = before != null && before.boot == now.boot && now.elapsed >= before.elapsed
        val up = if (sameStart) now.uptime - before!!.uptime else 0L
        val gone = if (sameStart) now.elapsed - before!!.elapsed else 0L
        val woke = awake && before != null &&
            (!before.awake || !sameStart || gone - up >= KidTimeLogic.DEEP_SLEEP_MS || gone >= KidTimeLogic.ASLEEP_GAP_MS)
        val newDay = day.isNotEmpty() && day != today
        val relit = lit(now.elapsed, display)
        day = today
        val ask = info != null && (woke || newDay || relit)
        if (ask) ask()
        val i = info ?: run { unreported = emptyMap(); return KidStep(KidVerdict.FREE) }
        val v = KidTimeLogic.verdict(i, app, ownPkg, leftS(now) ?: Long.MAX_VALUE, connected)
        if (v != KidVerdict.COUNTS) return KidStep(v, ask)
        if (awake && before?.awake == true && !ask)
            unreported = KidTimeLogic.counted(unreported, today, KidTimeLogic.gap(up, before.app == app))
        val left = leftS(now) ?: Long.MAX_VALUE
        // minutes added since the heads-up: it comes again before the new end
        if (left > i.warn_minutes * 60L + 60) warned = ""
        val key = "${i.viewer}:${i.day}"
        val warn = KidTimeLogic.shouldWarn(left, i.warn_minutes, warned, key)
        if (warn) warned = key
        return KidStep(if (left <= 0) KidVerdict.TIME_UP else v, ask, left.takeIf { warn })
    }

    /** The screen came on after a minute or more dark while this box stayed awake (the TV
     *  switched off by its own remote): as good as waking. A picture changing its refresh rate
     *  blinks the same signal for a moment, and isn't. */
    private fun lit(elapsed: Long, display: String): Boolean {
        val since = darkSince
        darkSince = if (display == "off") since ?: elapsed else null
        return display == "on" && since != null && elapsed - since >= KidTimeLogic.DARK_MS
    }

    /** The seconds [person] (the viewer) has left now; null for nobody, a grown-up or no limit. */
    fun leftS(now: KidNow, person: String = info?.viewer.orEmpty()): Long? {
        val i = info ?: return null
        val kid = KidTimeLogic.kid(i, person)?.takeIf { it.limited } ?: return null
        val waiting = (sent + taken).filter { it.person == person && (i.day.isEmpty() || it.day >= i.day) }.sumOf { it.seconds }
        val here = if (person == i.viewer) KidTimeLogic.unreportedSince(unreported, i.day) else 0L
        return KidTimeLogic.leftSeconds(kid, waiting, here, serverNow(now))
    }

    // --- what goes to the server ----------------------------------------------------------

    /** Whether the minute's report is due ([KidTimeLogic.reportDue]). */
    fun reportDue(now: KidNow): Boolean = KidTimeLogic.reportDue(unreported.values.sum(),
        lastReport?.let { now.elapsed - it } ?: Long.MAX_VALUE, leftS(now) ?: 1L)

    /** What was counted so far, as reports to send. */
    fun report(now: KidNow) {
        lastReport = now.elapsed
        info?.let { close(it, whole = false) }
    }

    /** [i]'s viewer's time, each server day's own, made into reports. What is under a second
     *  waits, unless they are done here ([whole]). */
    private fun close(i: KidTimeInfo, whole: Boolean = true) {
        if (i.viewer.isNotEmpty() && i.viewer != KidTimeLogic.ADULT) {
            for ((on, seconds) in KidTimeLogic.reports(unreported)) {
                sent = sent + KidTimeLogic.parts(seconds).map { KidReport(newId(), i.viewer, on, it) }
                unreported = KidTimeLogic.sent(unreported, on, seconds)
            }
        }
        if (whole) unreported = emptyMap()
    }

    /** A new connection: what an older one may have lost goes again. */
    fun connected() = onWire.clear()

    /** Everything the server has yet to hear on this connection, in order. */
    fun owed(): List<KidOwed> = buildList {
        sent.filter { it.id !in onWire }.forEach { add(KidOwed("used", it.id, it)) }
        if (asking && ASK !in onWire) add(KidOwed("ask", ASK))
        if (picked.isNotEmpty() && PICK !in onWire) add(KidOwed("viewer", PICK, person = picked))
    }

    fun wired(o: KidOwed) { onWire += o.id }

    /** Asked again on a connection that had already carried an older ask or pick. */
    fun again() { onWire -= ASK; onWire -= PICK }

    private companion object { const val ASK = "ask"; const val PICK = "pick" }
}

/** One message owed to the server: [op] with its [report] or [person]. */
data class KidOwed(val op: String, val id: String, val report: KidReport? = null, val person: String = "")

/** The day after [day], [days] on. */
internal fun dayPlus(day: String, days: Long): String = runCatching { LocalDate.parse(day).plusDays(days).toString() }.getOrDefault(day)
