package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** TV time for kids (#344): the server's `kid_time` block, and what the app in front means for who is watching. */
class KidTimeLogicTest {
    private val own = "app.homeframe.tv"
    private val robin = KidDay(id = "local_robin", name = "Robin", limited = true, allowed = 30, left_s = 600,
        blocked = listOf("com.example.chat"), free = listOf("org.example.reading"))
    private fun info(viewer: String = "local_robin", kid: KidDay = robin) =
        KidTimeInfo(on = true, viewer = viewer, people = listOf(kid, KidDay(id = "local_sky", name = "Sky")))

    @Test fun theConfigCarriesItAndAnOlderServerNothing() {
        val b = json.decodeFromString<Bundle>("""{"kid_time": {"on": true, "viewer": "local_robin", "warn_minutes": 10, "pin": true,
            "day": "2026-11-04", "at_ms": 1, "later": 1, "people": [{"id": "local_robin", "name": "Robin", "limited": true,
            "open": true, "gate_open": true, "chores_left": 0, "allowed": 30, "used_s": 1200, "left_s": 600,
            "blocked": ["com.example.chat"], "free": []}]}}""")
        val k = b.kid_time!!
        assertEquals(10, k.warn_minutes)
        assertEquals(600, k.people.single().left_s)
        assertNull(json.decodeFromString<Bundle>("{}").kid_time)
    }

    @Test fun homeframesOwnScreensAreNeverCountedOrLocked() {
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(), own, own, 0))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(), "", own, 0))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(null, "com.example.video", own, 0))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info().copy(on = false), "com.example.video", own, 0))
    }

    @Test fun aKidsAppCountsUntilTheirTimeIsUp() {
        assertEquals(KidVerdict.COUNTS, KidTimeLogic.verdict(info(), "com.example.video", own, 600))
        assertEquals(KidVerdict.COUNTS, KidTimeLogic.verdict(info(), KidTimeLogic.LIVE_TV, own, 1))
        assertEquals(KidVerdict.TIME_UP, KidTimeLogic.verdict(info(), "com.example.video", own, 0))
        assertFalse(KidTimeLogic.mayOpen(KidVerdict.TIME_UP))
        assertTrue(KidTimeLogic.mayOpen(KidVerdict.COUNTS))
    }

    @Test fun theirOwnAppsAreBlockedOrFree() {
        assertEquals(KidVerdict.BLOCKED, KidTimeLogic.verdict(info(), "com.example.chat", own, 600))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(), "org.example.reading", own, 0))
        // A kid with no daily limit still has their blocked apps.
        val sky = info("local_sky", robin.copy(id = "x"))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(sky, "com.example.video", own, 0))
    }

    @Test fun choresFirstAndNobodyPickedAndAGrownUp() {
        val gated = info(kid = robin.copy(gate_open = false, chores_left = 2))
        assertEquals(KidVerdict.CHORES_FIRST, KidTimeLogic.verdict(gated, "com.example.video", own, 600))
        // Blocked is said before chores: that app never opens for them.
        assertEquals(KidVerdict.BLOCKED, KidTimeLogic.verdict(gated, "com.example.chat", own, 600))
        assertEquals(KidVerdict.WHO, KidTimeLogic.verdict(info(""), "com.example.video", own, 600))
        assertEquals(KidVerdict.WHO, KidTimeLogic.verdict(info("local_gone"), "com.example.video", own, 600))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(KidTimeLogic.ADULT), "com.example.chat", own, 0))
    }

    @Test fun theTvCountsOnItsOwnClockBetweenReports() {
        assertEquals(600, KidTimeLogic.leftSeconds(robin, 0, 0))
        assertEquals(530, KidTimeLogic.leftSeconds(robin, 60, 10_999))
        assertEquals(0, KidTimeLogic.leftSeconds(robin, 600, 5_000))
        // Asleep, or a long gap (the app paused): nothing counted; a tick is never more than 5 s.
        assertEquals(0, KidTimeLogic.tick(1500, awake = false))
        assertEquals(1500, KidTimeLogic.tick(1500, awake = true))
        assertEquals(5000, KidTimeLogic.tick(600_000, awake = true))
        assertEquals(0, KidTimeLogic.tick(-20, awake = true))
    }

    @Test fun timeIsReportedEveryMinuteAndAtOnceAtTheEnd() {
        assertFalse(KidTimeLogic.reportDue(30_000, 30_000, 300))
        assertTrue(KidTimeLogic.reportDue(30_000, 60_000, 300))
        assertTrue(KidTimeLogic.reportDue(2_000, 1_000, 0))
        assertFalse(KidTimeLogic.reportDue(500, 120_000, 0))
    }

    @Test fun theHeadsUpComesOnceADay() {
        assertTrue(KidTimeLogic.shouldWarn(300, 5, "", "local_robin:2026-11-04"))
        assertFalse(KidTimeLogic.shouldWarn(301, 5, "", "local_robin:2026-11-04"))
        assertFalse(KidTimeLogic.shouldWarn(120, 5, "local_robin:2026-11-04", "local_robin:2026-11-04"))
        assertTrue(KidTimeLogic.shouldWarn(120, 5, "local_robin:2026-11-04", "local_robin:2026-11-05"))
        assertFalse(KidTimeLogic.shouldWarn(0, 5, "", "k"))
    }

    @Test fun minutesRoundUpAndFacesSayTheirDay() {
        assertEquals(1, KidTimeLogic.minutes(1))
        assertEquals(10, KidTimeLogic.minutes(600))
        assertEquals("left", KidTimeLogic.state(robin))
        assertEquals("done", KidTimeLogic.state(robin.copy(open = false, left_s = 0)))
        assertEquals("chores", KidTimeLogic.state(robin.copy(gate_open = false)))
        assertEquals("free", KidTimeLogic.state(KidDay(id = "local_sky")))
    }

    @Test fun thePinPadTakesFourToTwelveDigits() {
        var pin = ""
        for (key in listOf("4", "8", "x", "2")) pin = KidTimeLogic.pinAfter(pin, key)
        assertEquals("482", pin)
        assertFalse(KidTimeLogic.pinReady(pin))
        pin = KidTimeLogic.pinAfter(pin, "6")
        assertTrue(KidTimeLogic.pinReady(pin))
        assertEquals("482", KidTimeLogic.pinAfter(pin, "del"))
        assertEquals(12, (1..20).fold("") { p, _ -> KidTimeLogic.pinAfter(p, "1") }.length)
    }

    @Test fun aNewDayOrWakingAsksWhosWatchingAgain() {
        assertTrue(KidTimeLogic.askAgain(wasAwake = false, awake = true, lastDay = "2026-11-04", today = "2026-11-04"))
        assertTrue(KidTimeLogic.askAgain(wasAwake = true, awake = true, lastDay = "2026-11-04", today = "2026-11-05"))
        assertFalse(KidTimeLogic.askAgain(wasAwake = true, awake = true, lastDay = "2026-11-04", today = "2026-11-04"))
        assertFalse(KidTimeLogic.askAgain(wasAwake = true, awake = true, lastDay = "", today = "2026-11-04"))
        // A box whose deep sleep stops the loop (#364): it never saw the screen go off, but the
        // first look after waking comes long after the last one.
        assertTrue(KidTimeLogic.askAgain(wasAwake = true, awake = true, lastDay = "2026-11-04", today = "2026-11-04",
            sinceLastMs = KidTimeLogic.ASLEEP_GAP_MS))
        assertFalse(KidTimeLogic.askAgain(wasAwake = true, awake = true, lastDay = "2026-11-04", today = "2026-11-04",
            sinceLastMs = 9_000))
        assertFalse(KidTimeLogic.askAgain(wasAwake = true, awake = false, lastDay = "2026-11-04", today = "2026-11-04",
            sinceLastMs = KidTimeLogic.ASLEEP_GAP_MS))
    }

    @Test fun aTwoHourShowIsCountedToTheSecond() {
        // #364, on the JVM: KidTime.onForeground's steps over a two-hour film, the loop's looks
        // 1.4 to 1.7 s apart (and a 4 s stall now and then), a report a minute, and the server's
        // block back after each (KidTime.set: its left_s, the TV's sent-but-unconfirmed gone).
        val day = "2026-12-31"
        var server = robin.copy(allowed = 180, left_s = 180 * 60)
        var unreported = emptyMap<String, Long>()
        var unconfirmed = 0L
        var now = 0L
        var lastReport = 0L
        val rnd = java.util.Random(364)
        while (now < 2 * 3600_000L) {
            val step = if (rnd.nextInt(200) == 0) 4_000L else 1_400L + rnd.nextInt(301)
            now += step
            unreported = KidTimeLogic.counted(unreported, day, KidTimeLogic.tick(step, awake = true))
            val left = KidTimeLogic.leftSeconds(server, unconfirmed, KidTimeLogic.unreportedSince(unreported, day))
            if (KidTimeLogic.reportDue(unreported.values.sum(), now - lastReport, left)) {
                for ((on, seconds) in KidTimeLogic.reports(unreported)) {
                    unreported = KidTimeLogic.sent(unreported, on, seconds)
                    unconfirmed += seconds
                }
                lastReport = now
                // the server's answer: what it counted, and the block that says so
                server = server.copy(used_s = server.used_s + unconfirmed.toInt(), left_s = server.left_s - unconfirmed.toInt())
                unconfirmed = 0
            }
        }
        val counted = server.used_s * 1000L + unreported.values.sum()
        assertEquals(now, counted)
        // What the chip says is the minutes left of the whole three hours, to the second.
        val left = KidTimeLogic.leftSeconds(server, unconfirmed, KidTimeLogic.unreportedSince(unreported, day))
        assertEquals(180 * 60 - now / 1000, left)
    }

    // --- the leftovers (#364) ------------------------------------------------------------

    @Test fun aFaceIsTheirPhotoInTheirCropWithTheColorAsFallback() {
        val b = json.decodeFromString<Bundle>("""{"kid_time": {"on": true, "people": [{"id": "local_robin", "name": "Robin",
            "photo": "/api/tv/kid-time/photo/local_robin?v=3", "crop": {"focal_x": 0.25, "focal_y": 0.5, "zoom": 2.0}, "pin": true}]}}""")
        val robin = b.kid_time!!.people.single()
        assertTrue(robin.pin)
        assertEquals("http://hub:8000/api/tv/kid-time/photo/local_robin?v=3", KidTimeLogic.photoUrl("http://hub:8000/", robin.photo))
        assertEquals(-0.5f to 0f, KidTimeLogic.faceBias(robin.crop))
        // an older server: no photo, no PIN, the default crop
        val old = KidDay(id = "local_sky")
        assertNull(KidTimeLogic.photoUrl("http://hub:8000", old.photo))
        assertFalse(old.pin)
        assertEquals(0f to -0.24f, KidTimeLogic.faceBias(old.crop).let { (x, y) -> x to Math.round(y * 100) / 100f })
        assertEquals(1f to 1f, KidTimeLogic.faceBias(FaceCrop(focal_x = 3f, focal_y = 9f)))
    }

    @Test fun timeCountedOverMidnightIsEachDaysOwn() {
        var unreported = KidTimeLogic.counted(emptyMap(), "2026-11-04", 600_500)
        unreported = KidTimeLogic.counted(unreported, "2026-11-05", 300_000)
        unreported = KidTimeLogic.counted(unreported, "2026-11-05", 0)
        assertEquals(listOf("2026-11-04" to 600L, "2026-11-05" to 300L), KidTimeLogic.reports(unreported))
        // only the block's own day and after count against it
        assertEquals(300_000L, KidTimeLogic.unreportedSince(unreported, "2026-11-05"))
        assertEquals(900_500L, KidTimeLogic.unreportedSince(unreported, "2026-11-04"))
        assertEquals(900_500L, KidTimeLogic.unreportedSince(unreported, ""))
        // sent: what's left under a second waits; a day with nothing left goes
        unreported = KidTimeLogic.sent(unreported, "2026-11-04", 600)
        assertEquals(mapOf("2026-11-04" to 500L, "2026-11-05" to 300_000L), unreported)
        assertEquals(listOf("2026-11-05" to 300L), KidTimeLogic.reports(unreported))
        assertEquals(mapOf("2026-11-04" to 500L), KidTimeLogic.sent(unreported, "2026-11-05", 300))
    }

    @Test fun aRestartKeepsWhatWasCountedAndTheNewestBlock() {
        val kept = KidTimeSaved(info(), mapOf("2026-11-04" to 45_000L), 60)
        val again = json.decodeFromString(KidTimeSaved.serializer(), json.encodeToString(KidTimeSaved.serializer(), kept))
        assertEquals(kept, again)
        // the restored block, less what was counted: not the minute back
        assertEquals(600 - 60 - 45L, KidTimeLogic.leftSeconds(robin, again.unconfirmed_s, KidTimeLogic.unreportedSince(again.unreported, "")))
        // the cached config's older block never replaces it; a newer one, or none kept, does
        val at = info().copy(at_ms = 2_000)
        assertFalse(KidTimeLogic.cachedIsNewer(at, info().copy(at_ms = 1_000)))
        assertFalse(KidTimeLogic.cachedIsNewer(at, null))
        assertTrue(KidTimeLogic.cachedIsNewer(at, info().copy(at_ms = 3_000)))
        assertTrue(KidTimeLogic.cachedIsNewer(null, info()))
    }

    /** #367: bedtime ends the TV's time whatever is left, on this TV's own clock too. */
    @Test fun bedtimeStopsTheTimeLeftEvenOffline() {
        val at = 1_800_000_000_000L
        val bed = robin.copy(ends_ms = at + 120_000)
        assertEquals(120, KidTimeLogic.leftSeconds(bed, 0, 0, at))
        assertEquals(0, KidTimeLogic.leftSeconds(bed, 0, 0, at + 200_000))
        // no bedtime, or no clock: the minutes alone
        assertEquals(600, KidTimeLogic.leftSeconds(robin, 0, 0, at))
        assertEquals(600, KidTimeLogic.leftSeconds(bed, 0, 0))
        assertEquals("left", KidTimeLogic.state(bed, at))
        assertEquals("bedtime", KidTimeLogic.state(bed, at + 120_000))
        assertEquals("bedtime", KidTimeLogic.state(robin.copy(bedtime_up = true), at))
        assertTrue(KidTimeLogic.bedtime(bed, at + 120_000))
        assertFalse(KidTimeLogic.bedtime(robin, at))
    }

    @Test fun aKidsConsoleTimeComesInTheBlock() {
        val b = json.decodeFromString<Bundle>("""{"kid_time": {"on": true, "people": [{"id": "local_robin", "limited": true,
            "ends_ms": 5, "bedtime_up": false, "console": {"open": true}}, {"id": "local_sky"}]}}""")
        val people = b.kid_time!!.people
        assertEquals(5L, people[0].ends_ms)
        assertTrue(people[0].console!!.open)
        assertNull(people[1].console)
    }

    /** #367: a TV whose clock is wrong still stops at the server's bedtime. */
    @Test fun bedtimeGoesByTheServersClockNotTheTvs() {
        val server = 1_800_000_000_000L
        val bed = robin.copy(ends_ms = server + 120_000)
        // This TV's clock is ten minutes slow: on its own it would give ten minutes too many.
        val local = server - 600_000
        val skew = KidTimeLogic.skew(info(kid = bed).copy(at_ms = server), local)
        assertEquals(600_000L, skew)
        assertEquals(120, KidTimeLogic.leftSeconds(bed, 0, 0, KidTimeLogic.serverNow(local, skew)))
        assertEquals(0, KidTimeLogic.leftSeconds(bed, 0, 0, KidTimeLogic.serverNow(local + 120_000, skew)))
        assertEquals("bedtime", KidTimeLogic.state(bed, KidTimeLogic.serverNow(local + 120_000, skew)))
        // No stamp: no correction.
        assertEquals(0L, KidTimeLogic.skew(info(kid = bed), local))
        assertEquals(0L, KidTimeLogic.skew(null, local))
        // Kept across a restart.
        val saved = json.decodeFromString(KidTimeSaved.serializer(), json.encodeToString(KidTimeSaved.serializer(), KidTimeSaved(skew_ms = skew)))
        assertEquals(skew, saved.skew_ms)
    }

    // --- Games and TV time (#355): the house picks whether the Games screen counts ---

    @Test fun theConfigSaysWhetherGamesCountAndAnOlderServerThatTheyDont() {
        assertTrue(json.decodeFromString<Bundle>("""{"games": true, "games_tv_time": true}""").games_tv_time)
        assertFalse(json.decodeFromString<Bundle>("""{"games": true}""").games_tv_time)
        assertFalse(json.decodeFromString<Bundle>("{}").games_tv_time)
    }

    @Test fun gamesNotCountedAreHomeframesOwnScreenNeverGatedOrCounted() {
        val app = KidTimeLogic.inFront(liveTv = false, games = true, gamesCount = false, foreground = own, ownPkg = own)
        assertEquals(own, app)
        assertEquals(own, KidTimeLogic.gamesApp(false, own))
        // Time up, chores first, bedtime, nobody picked: Games still opens and nothing counts.
        for (i in listOf(info(), info(kid = robin.copy(gate_open = false)), info(""),
            info(kid = robin.copy(bedtime_up = true, left_s = 0)))) {
            assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(i, app, own, 0))
            assertTrue(KidTimeLogic.mayOpen(KidTimeLogic.verdict(i, KidTimeLogic.gamesApp(false, own), own, 0)))
        }
    }

    @Test fun gamesCountedTakeTheSameGateAsAnApp() {
        val games = KidTimeLogic.gamesApp(true, own)
        assertEquals(KidTimeLogic.GAMES, games)
        assertEquals(KidVerdict.COUNTS, KidTimeLogic.verdict(info(), games, own, 600))
        assertEquals(KidVerdict.TIME_UP, KidTimeLogic.verdict(info(), games, own, 0))
        assertEquals(KidVerdict.CHORES_FIRST, KidTimeLogic.verdict(info(kid = robin.copy(gate_open = false)), games, own, 600))
        assertEquals(KidVerdict.WHO, KidTimeLogic.verdict(info(""), games, own, 600))
        // Bedtime: its seconds left are none, whatever the day had.
        val bed = robin.copy(ends_ms = 1_000_000)
        assertEquals(KidVerdict.TIME_UP, KidTimeLogic.verdict(info(kid = bed), games, own,
            KidTimeLogic.leftSeconds(bed, 0, 0, nowMs = 1_000_000)))
        // A grown-up watching, or a kid with no daily limit: free.
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(KidTimeLogic.ADULT), games, own, 0))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(info(kid = robin.copy(limited = false)), games, own, 0))
        assertFalse(KidTimeLogic.mayOpen(KidTimeLogic.verdict(info(), games, own, 0)))
    }

    @Test fun minutesOnTheGamesScreenCountIntoTheKidsDayLikeAnApp() {
        // The loop's step, as KidTime.onForeground takes it: the app in front, its verdict, the tick counted.
        var unreported = emptyMap<String, Long>()
        val app = KidTimeLogic.inFront(liveTv = false, games = true, gamesCount = true, foreground = own, ownPkg = own)
        assertEquals(KidTimeLogic.GAMES, app)
        repeat(40) {   // a minute of 1.5 s looks
            val left = KidTimeLogic.leftSeconds(robin, 0, KidTimeLogic.unreportedSince(unreported, "2026-12-29"))
            if (KidTimeLogic.verdict(info(), app, own, left) == KidVerdict.COUNTS)
                unreported = KidTimeLogic.counted(unreported, "2026-12-29", KidTimeLogic.tick(1_500, awake = true))
        }
        assertEquals(60_000L, unreported["2026-12-29"])
        assertEquals(listOf("2026-12-29" to 60L), KidTimeLogic.reports(unreported))
        assertEquals(540L, KidTimeLogic.leftSeconds(robin, 0, unreported.values.sum()))
        // The heads-up comes for Games as for any app.
        assertTrue(KidTimeLogic.shouldWarn(240, 5, "", "local_robin:2026-12-29"))
    }

    @Test fun liveTvInFrontIsLiveTvAndOtherwiseAndroidsApp() {
        assertEquals(KidTimeLogic.LIVE_TV, KidTimeLogic.inFront(true, false, true, own, own))
        assertEquals("com.example.video", KidTimeLogic.inFront(false, false, true, "com.example.video", own))
    }
}
