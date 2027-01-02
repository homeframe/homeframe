package app.homeframe.tv

import kotlinx.serialization.Serializable
import java.time.Instant
import java.time.ZoneId

/*
 * TV time for kids (#344): the server's `kid_time` block and what it means for the app in front.
 * The server keeps the minutes (its shared allowance ledger) and who is watching; this TV counts
 * the seconds a counting app is in front, reports them, warns before the end and, at the end,
 * goes back to its own home screen with the kid's apps locked (KidTime.kt does the Android
 * part). Between reports it counts on its own clock, so a TV off the network still stops at
 * zero. No Android in here (unit-tested).
 */

/** Where in a kid's photo their face is (People's crop): 0..1 across and down, and how close. */
@Serializable data class FaceCrop(val focal_x: Float = .5f, val focal_y: Float = .38f, val zoom: Float = 1f)

/** A kid's console time (#341), for a grown-up's "+15" on this TV (#367): only whether it's open. */
@Serializable data class KidConsole(val open: Boolean = true)

/** One kid's TV day as the server last said it, with their own apps. */
@Serializable data class KidDay(
    val id: String = "", val name: String = "", val colour: String = "",
    /** Their face on the picker: the server's address for their People photo, "" for none (#364). */
    val photo: String = "", val crop: FaceCrop = FaceCrop(),
    /** Picking them takes their PIN, or a grown-up's (#364): so a sibling can't pick them. */
    val pin: Boolean = false,
    /** False: no daily limit (the parents left them free); their blocked apps still apply. */
    val limited: Boolean = false,
    val open: Boolean = true, val gate_open: Boolean = true, val chores_left: Int = 0,
    val allowed: Int = 0, val used_s: Int = 0, val left_s: Int = 0,
    /** Bedtime (#367): when today's TV time ends whatever is left, ms since 1970 (0: none). */
    val ends_ms: Long = 0, val bedtime_up: Boolean = false,
    val blocked: List<String> = emptyList(), val free: List<String> = emptyList(),
    /** Their console time, when they have some: a grown-up can add to it here too. */
    val console: KidConsole? = null,
)

/** The TV's `kid_time`: [viewer] is a kid's id, "adult", or "" for nobody picked yet. */
@Serializable data class KidTimeInfo(
    val on: Boolean = false, val viewer: String = "", val people: List<KidDay> = emptyList(),
    val warn_minutes: Int = 5, val pin: Boolean = false, val day: String = "", val at_ms: Long = 0,
    /** When [day] ends on the server's clock, ms since 1970 (0: an older server). */
    val day_ends_ms: Long = 0,
)

/**
 * What this TV keeps across a restart (#364): the latest block, and the time it counted that the
 * server has not (by local day, [KidTimeLogic.unreportedSince]) or has not said back yet. Applied
 * before anything plays, so a restart offline never hands back a minute or the morning's block.
 */
@Serializable data class KidTimeSaved(
    val info: KidTimeInfo? = null, val unreported: Map<String, Long> = emptyMap(), val unconfirmed_s: Long = 0,
    /** The server's clock less this TV's, from the last block straight from the server (#367). */
    val skew_ms: Long = 0,
    /** Reports the server hasn't answered, and ones it has that the block doesn't show yet. */
    val sent: List<KidReport> = emptyList(), val taken: List<KidReport> = emptyList(),
    /** KidTimeCount's own: who's watching still to be told, the heads-up given, the last look,
     *  and the server's time reached. */
    val asking: Boolean = false, val picked: String = "", val warned: String = "", val day: String = "",
    val last: KidSeen? = null, val anchor: KidAnchor? = null, val seen_ms: Long = 0,
)

/** Time used, as sent: the same [id] every time it is sent, so the server counts it once. */
@Serializable data class KidReport(val id: String, val person: String, val day: String, val seconds: Long)

/** The last look at the TV: when (since it started, with and without deep sleep), and what it saw. */
@Serializable data class KidSeen(val elapsed: Long, val uptime: Long, val boot: Int, val awake: Boolean, val app: String)

/** The server's time at a moment of this TV's forward-only clock. */
@Serializable data class KidAnchor(val server: Long, val elapsed: Long, val boot: Int)

/** What the app in front means: let it be, count it, or take the TV home and say why. */
enum class KidVerdict { FREE, COUNTS, BLOCKED, TIME_UP, CHORES_FIRST, WHO }

object KidTimeLogic {
    /** Homeframe's own Live TV (#310), which plays inside this app, as the server names it. */
    const val LIVE_TV = "homeframe.live_tv"
    /** Homeframe's own Games screen (#355), also inside this app: an app like any other for TV
     *  time, but only where the house counts games as TV time (the server's `games_tv_time`). */
    const val GAMES = "homeframe.games"
    /** An app Android won't name (no usage access): it counts like any other. */
    const val UNNAMED = "homeframe.unnamed_app"
    const val ADULT = "adult"
    /** The TV's own Settings, by maker: Android TV, older boxes, Fire TV. */
    val SETTINGS = setOf("com.android.tv.settings", "com.android.settings", "com.amazon.tv.settings", "com.amazon.tv.settings.v2")
    /** The most seconds one report carries: the server takes no more at once (allowance MOST_PER_REPORT). */
    const val MOST_REPORT_S = 3_600L
    /** A gap this much longer on the clock that runs through deep sleep than on the other: it slept. */
    const val DEEP_SLEEP_MS = 5_000L
    /** The TV dark this long, then lit, with its box awake throughout: woken (KidTimeCount.lit). */
    const val DARK_MS = 60_000L
    /** Time counted is sent at most this often (and at once when it runs out). */
    const val REPORT_EVERY_MS = 60_000L
    /** A gap between two looks longer than this is the TV asleep or the app paused, not watching. */
    const val MOST_TICK_MS = 5_000L
    /** A grown-up's choices for more time, in minutes. */
    val MORE = listOf(15, 30, 60)

    fun kid(info: KidTimeInfo?, id: String): KidDay? = info?.people?.firstOrNull { it.id == id }

    /** Seconds [kid] has left now: the server's, less what this TV counted that the server has
     *  not counted yet ([unconfirmedS] sent, [unreportedMs] not sent), and never past their
     *  bedtime at [nowMs], the server's time ([serverNow]; #367: so a TV off the network, or with
     *  a wrong clock, stops at bedtime too). Never below zero. */
    fun leftSeconds(kid: KidDay, unconfirmedS: Long, unreportedMs: Long, nowMs: Long = 0L): Long {
        val left = maxOf(0L, kid.left_s - unconfirmedS - unreportedMs / 1000)
        if (kid.ends_ms <= 0 || nowMs <= 0) return left
        return minOf(left, maxOf(0L, (kid.ends_ms - nowMs) / 1000))
    }

    /** How far the server's clock is ahead of this TV's (#367), from a block straight from the
     *  server ([KidTimeInfo.at_ms]) received at [localMs]: so a TV whose clock is wrong still
     *  stops at bedtime. 0 for a block with no stamp. A cached block's stamp is old: not used. */
    fun skew(info: KidTimeInfo?, localMs: Long): Long =
        if (info == null || info.at_ms <= 0 || localMs <= 0) 0 else info.at_ms - localMs

    /** The server's time now, by this TV's clock [localMs] and the [skewMs] last measured. */
    fun serverNow(localMs: Long, skewMs: Long): Long = localMs + skewMs

    /** Whether [kid]'s bedtime has come at [nowMs]: the server said so, or its time has passed. */
    fun bedtime(kid: KidDay, nowMs: Long): Boolean =
        kid.bedtime_up || (kid.ends_ms > 0 && nowMs > 0 && nowMs >= kid.ends_ms)

    /** Time counted and not sent, in ms, on [day] and after: what counts against a block of that
     *  day. Time from before it (offline over midnight) is the day before's, sent as its own. */
    fun unreportedSince(unreported: Map<String, Long>, day: String): Long =
        unreported.filterKeys { day.isEmpty() || it >= day }.values.sum()

    /** [unreported] with [ms] more counted on [day] (the TV's own local date). */
    fun counted(unreported: Map<String, Long>, day: String, ms: Long): Map<String, Long> =
        if (ms <= 0) unreported else unreported + (day to (unreported[day] ?: 0L) + ms)

    /** The server's day at [serverMs]: the block's, moved on past each midnight since the one it
     *  named ([KidTimeInfo.day_ends_ms]); with an older server, this TV's own calendar's. */
    fun dayAt(info: KidTimeInfo?, serverMs: Long): String {
        if (info == null || info.day.isEmpty() || info.day_ends_ms <= 0)
            return Instant.ofEpochMilli(serverMs).atZone(ZoneId.systemDefault()).toLocalDate().toString()
        return if (serverMs < info.day_ends_ms) info.day else dayPlus(info.day, 1 + (serverMs - info.day_ends_ms) / 86_400_000L)
    }

    /** [seconds] in reports the server takes whole: hours offline are several, not one cut short. */
    fun parts(seconds: Long): List<Long> = buildList {
        var left = seconds
        while (left > 0) { val one = minOf(left, MOST_REPORT_S); add(one); left -= one }
    }

    /** How much of the time since the last look counts. A short one all of it; a longer one (this
     *  app stopped and started again, or stalled) too when the [same] app is in front at both
     *  ends; else no more than [MOST_TICK_MS]. */
    fun gap(sinceMs: Long, same: Boolean): Long =
        if (same && sinceMs < ASLEEP_GAP_MS) maxOf(0L, sinceMs) else tick(sinceMs, awake = true)

    /** What to send, oldest day first: each day's whole seconds (a day with under one waits). */
    fun reports(unreported: Map<String, Long>): List<Pair<String, Long>> =
        unreported.toSortedMap().mapNotNull { (day, ms) -> (ms / 1000).takeIf { it > 0 }?.let { day to it } }

    /** [unreported] once [seconds] of [day]'s were sent; a day with nothing left goes. */
    fun sent(unreported: Map<String, Long>, day: String, seconds: Long): Map<String, Long> {
        val left = (unreported[day] ?: 0L) - seconds * 1000
        return if (left > 0) unreported + (day to left) else unreported - day
    }

    /** Whether a block from the cached config replaces the one this TV kept: only a newer one. A
     *  block straight from the server always does. */
    fun cachedIsNewer(kept: KidTimeInfo?, cached: KidTimeInfo?): Boolean =
        kept == null || (cached != null && cached.at_ms > kept.at_ms)

    /** Where the photo's face sits in a round frame: -1..1 across and down, for its alignment. */
    fun faceBias(crop: FaceCrop): Pair<Float, Float> =
        (crop.focal_x.coerceIn(0f, 1f) * 2 - 1) to (crop.focal_y.coerceIn(0f, 1f) * 2 - 1)

    /** A kid's photo address on this TV's server; null: draw their color. */
    fun photoUrl(hub: String, photo: String): String? =
        if (photo.isBlank() || hub.isBlank()) null else hub.trimEnd('/') + (if (photo.startsWith("/")) photo else "/$photo")

    /**
     * What [app] in front means for whoever is watching, with [leftS] seconds left. Homeframe's own
     * screens ([ownPkg]: home, its pages, the screensaver) are never counted or locked; Live TV,
     * inside this app, comes as [LIVE_TV]. The TV's Settings are a grown-up's wherever a kid has
     * a limit or a blocked app: from there Homeframe can be stopped or removed. With the server
     * away and nobody picked they open, as no PIN can be checked then and the Wi-Fi may be why.
     */
    fun verdict(info: KidTimeInfo?, app: String, ownPkg: String, leftS: Long, connected: Boolean = true): KidVerdict {
        if (info == null || !info.on || app.isEmpty() || app == ownPkg) return KidVerdict.FREE
        if (info.viewer == ADULT) return KidVerdict.FREE
        val kid = kid(info, info.viewer) ?: return if (!connected && app in SETTINGS) KidVerdict.FREE else KidVerdict.WHO
        return when {
            app in SETTINGS && app !in kid.free && (kid.limited || kid.blocked.isNotEmpty()) -> KidVerdict.BLOCKED
            app in kid.blocked -> KidVerdict.BLOCKED
            app in kid.free || !kid.limited -> KidVerdict.FREE
            !kid.gate_open -> KidVerdict.CHORES_FIRST
            leftS <= 0 -> KidVerdict.TIME_UP
            else -> KidVerdict.COUNTS
        }
    }

    /** What the Games screen is for TV time: [GAMES] where the house counts games as TV time
     *  ([counts]), else Homeframe's own screen ([ownPkg]), never counted or stopped (#355). */
    fun gamesApp(counts: Boolean, ownPkg: String): String = if (counts) GAMES else ownPkg

    /** The app in front for TV time: Live TV or the Games screen when one is open in this app
     *  ([liveTv], [games]: Live TV first, it is watched), else what Android says is in front. */
    fun inFront(liveTv: Boolean, games: Boolean, gamesCount: Boolean, foreground: String, ownPkg: String): String = when {
        liveTv -> LIVE_TV
        games -> gamesApp(gamesCount, ownPkg)
        else -> foreground
    }

    /** Whether [app] may be opened now (the launch gate): what the verdict lets be or counts. */
    fun mayOpen(v: KidVerdict) = v == KidVerdict.FREE || v == KidVerdict.COUNTS

    /** How long since the last look counts: only while the TV is awake, and never a long gap. */
    fun tick(sinceLastMs: Long, awake: Boolean): Long = if (!awake || sinceLastMs <= 0) 0 else minOf(sinceLastMs, MOST_TICK_MS)

    /** Whether to send what was counted: a minute since the last report, or none left at all. */
    fun reportDue(unreportedMs: Long, sinceReportMs: Long, leftS: Long): Boolean =
        unreportedMs >= 1000 && (sinceReportMs >= REPORT_EVERY_MS || leftS <= 0)

    /** The heads-up: once a viewer's day, when [leftS] first falls to the warning or under. */
    fun shouldWarn(leftS: Long, warnMinutes: Int, warnedKey: String, key: String): Boolean =
        leftS in 1..warnMinutes * 60L && warnedKey != key

    /** Minutes left as said: rounded up, so the last seconds still say "1 min". */
    fun minutes(leftS: Long): Int = ((leftS + 59) / 60).toInt()

    /** What a kid's face says on the picker: their time left, done, bedtime, or after chores. */
    fun state(kid: KidDay, nowMs: Long = 0L, leftS: Long = kid.left_s.toLong()): String = when {
        !kid.limited -> "free"
        !kid.gate_open -> "chores"
        bedtime(kid, nowMs) -> "bedtime"
        !kid.open || leftS <= 0 -> "done"
        else -> "left"
    }

    /** The PIN pad's digits after [key] ("0"-"9", "del"): 4 to 12 digits, as the server takes. */
    fun pinAfter(pin: String, key: String): String = when {
        key == "del" -> pin.dropLast(1)
        key.length == 1 && key[0].isDigit() && pin.length < 12 -> pin + key
        else -> pin
    }

    fun pinReady(pin: String) = pin.length in 4..12

    /** A gap this long between two looks is the box asleep (#364): a Google TV Streamer's deep
     *  sleep stops the loop, so it never saw the screen go off; it wakes to a look much later. */
    const val ASLEEP_GAP_MS = 10 * 60_000L

    /** Whether the reason on screen has passed (minutes added or the chores let go from a phone):
     *  then the screen goes, and the app can be opened. */
    fun passed(why: KidVerdict?, kid: KidDay, leftS: Long): Boolean = when (why) {
        KidVerdict.TIME_UP -> kid.open && leftS > 0
        KidVerdict.CHORES_FIRST -> kid.gate_open
        else -> false
    }

    /**
     * Whose sound to stop, of the apps [playing] behind Homeframe (their media sessions): every
     * app a kid may not use now, and with nobody picked only the one the TV just came home from
     * ([from]). Music the house plays here ([houseMusic]: music mode, through the [cast]
     * receivers) is not a kid's show.
     */
    fun hush(playing: List<String>, from: String, kidWatching: Boolean, houseMusic: Boolean, cast: Set<String>,
             verdict: (String) -> KidVerdict): List<String> = playing.distinct().filter { app ->
        !(houseMusic && app in cast) && (kidWatching || app == from) && !mayOpen(verdict(app))
    }

    /** What the count goes by: the app in front, or one still playing in a corner (picture in
     *  picture) when the app in front is free ([verdict] of each). */
    fun watched(front: String, corner: String, verdict: (String) -> KidVerdict): String =
        if (corner.isNotEmpty() && verdict(front) == KidVerdict.FREE && verdict(corner) != KidVerdict.FREE) corner else front
}
