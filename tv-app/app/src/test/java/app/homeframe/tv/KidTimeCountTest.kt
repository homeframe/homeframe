package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset

/**
 * The count behind TV time for kids (#364, KidTimeCount.kt) over hours of a made-up evening: a TV
 * whose clocks the test moves, and a server that counts what it is sent as backend
 * tv/kid_time.py does.
 */
class KidTimeCountTest {
    private val own = "app.homeframe.tv"
    private val show = "com.example.video"
    private val noon = Instant.parse("2026-12-30T12:00:00Z").toEpochMilli()

    /** The server: minutes a day, the seconds it was sent, who is watching; reports counted once by id. */
    private inner class House(var minutes: Int = 60, var at: Long = noon) {
        val used = mutableMapOf<Pair<String, String>, Long>()
        val ids = mutableSetOf<String>()
        var viewer = "robin"
        var bedtime = 0L
        var up = true
        var skyPin = false
        fun day(): String = Instant.ofEpochMilli(at).atZone(ZoneOffset.UTC).toLocalDate().toString()
        private fun kid(id: String, name: String) = KidDay(id = id, name = name, limited = true, pin = skyPin && id == "sky",
            left_s = maxOf(0L, minutes * 60 - (used[id to day()] ?: 0L)).toInt(), ends_ms = bedtime)
        fun block() = KidTimeInfo(on = true, viewer = viewer, people = listOf(kid("robin", "Robin"), kid("sky", "Sky")), day = day(), at_ms = at,
            day_ends_ms = Instant.parse(day() + "T00:00:00Z").toEpochMilli() + 86_400_000L)
        fun take(r: KidReport) { if (ids.add(r.id)) used.merge(r.person to r.day, minOf(r.seconds, 3_600L), Long::plus) }
    }

    /** The TV: its clocks, and KidTime.onForeground's steps around the count. */
    private inner class Tv(val house: House) {
        var n = 0
        var count = KidTimeCount { "r${n++}" }
        var elapsed = 50_000L
        var uptime = 50_000L
        var wallOff = 0L          // how wrong the date in Settings is
        var boot = 1
        var app = show
        var awake = true
        var display = ""
        /** Connected, and whether the server's answers arrive (a socket can die after the server read it). */
        var connected = true
        var answers = true
        var warnings = 0
        var upAt: Long? = null
        fun now() = KidNow(elapsed, uptime, house.at + wallOff, boot)
        init { connect() }

        fun connect() { connected = true; count.connected(); count.onBlock(house.block(), now(), live = true); tell() }

        fun tell() {
            if (!connected || !house.up) return
            var changed = false
            for (o in count.owed()) {
                when (o.op) {
                    "used" -> house.take(o.report!!)
                    "ask" -> house.viewer = ""
                    "viewer" -> house.viewer = o.person
                }
                count.wired(o); changed = true
                if (answers) count.onResult(o.op, o.id, true, "")
            }
            if (changed && answers) count.onBlock(house.block(), now(), live = true)
        }

        fun look(): KidStep {
            val step = count.look(now(), app, awake, own, display, connected)
            if (step.asked) count.again()
            if (step.warnS != null) warnings++
            if (step.verdict == KidVerdict.TIME_UP) { if (upAt == null) upAt = house.at; count.report(now()); app = own }
            if (count.reportDue(now())) count.report(now())
            tell()
            return step
        }

        fun pass(ms: Long, asleep: Boolean = false) { elapsed += ms; if (!asleep) uptime += ms; house.at += ms }

        /** [ms] of the loop's looks, 1.4 to 1.7 s apart, with a stall of 4 s now and then. */
        fun run(ms: Long, rnd: java.util.Random = java.util.Random(364)) {
            val end = house.at + ms
            while (house.at < end) {
                pass(minOf(end - house.at, if (rnd.nextInt(200) == 0) 4_000L else 1_400L + rnd.nextInt(301)))
                look()
            }
        }

        fun restart() {
            val text = json.encodeToString(KidTimeSaved.serializer(), count.saved())
            count = KidTimeCount { "r${n++}" }
            count.restore(json.decodeFromString(KidTimeSaved.serializer(), text))
        }
    }

    private val minute = 60_000L
    private val hour = 60 * minute

    @Test fun aTwoHourShowIsCountedToTheSecond() {
        val house = House(minutes = 180); val tv = Tv(house)
        tv.look()
        tv.run(2 * hour)
        tv.count.report(tv.now()); tv.tell()
        assertEquals(2 * 3600.0, house.used["robin" to "2026-12-30"]!!.toDouble(), 2.0)
        assertEquals(3600.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
    }

    @Test fun theShowStopsWhenTheMinutesAreUpAndTheServerHasThemAll() {
        val house = House(minutes = 60); val tv = Tv(house)
        tv.look()
        tv.run(90 * minute)
        assertEquals(60.0, (tv.upAt!! - noon) / 60_000.0, .05)
        assertEquals(3600L, house.used["robin" to "2026-12-30"])
        assertEquals(1, tv.warnings)
    }

    @Test fun hoursWithTheServerAwayAreAllCountedOnceItIsBack() {
        val house = House(minutes = 240); val tv = Tv(house)
        tv.look()
        tv.run(5 * minute)
        tv.connected = false
        tv.run(3 * hour)
        assertEquals(55 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
        tv.connect()
        // more than an hour goes as several reports: the server takes an hour at most in one
        assertEquals(185 * 60.0, house.used["robin" to "2026-12-30"]!!.toDouble(), 61.0)
        tv.run(2 * minute)
        assertEquals(53 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
    }

    @Test fun reportsLostOrUnansweredOnADyingConnectionAreCountedOnce() {
        val house = House(minutes = 120); val tv = Tv(house)
        tv.look()
        // Ten minutes of a socket that looks open: the server never reads it.
        house.up = false
        tv.run(10 * minute)
        // Ten more where the server reads, but its answers never arrive.
        house.up = true; tv.answers = false
        tv.count.connected()
        tv.run(10 * minute)
        assertEquals(100 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
        tv.answers = true
        tv.connect()
        tv.count.report(tv.now()); tv.tell()
        assertEquals(20 * 60.0, house.used["robin" to "2026-12-30"]!!.toDouble(), 2.0)
        assertEquals(100 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
    }

    @Test fun theAppRestartingLosesNothingWithTheShowStillOn() {
        val house = House(minutes = 60); val tv = Tv(house)
        tv.look()
        tv.connected = false
        repeat(10) {
            tv.run(3 * minute)
            // killed, and back a little later with the show still in front
            tv.restart()
            tv.pass(9_000)
            tv.look()
        }
        assertEquals(60 * 60 - 10 * (180 + 9).toDouble(), tv.count.leftS(tv.now())!!.toDouble(), 3.0)
        assertEquals("robin", tv.count.info!!.viewer)
    }

    @Test fun theClockInSettingsGivesNoMoreTime() {
        for (change in listOf(-24 * hour, -2 * hour, 2 * hour, 400 * 24 * hour)) {
            val house = House(minutes = 60); val tv = Tv(house)
            tv.look()
            tv.run(10 * minute)
            tv.connected = false
            tv.wallOff = change
            tv.run(20 * minute)
            assertEquals("clock moved $change", 30 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
            assertEquals("robin", tv.count.info!!.viewer)
            tv.run(40 * minute)
            assertEquals(60.0, (tv.upAt!! - noon) / 60_000.0, .05)
            tv.connect()
            // all of it on the day it was, whatever date the TV showed
            assertEquals(mapOf(("robin" to "2026-12-30") to 3600L), house.used)
        }
    }

    @Test fun bedtimeHoldsWithTheClockSetBackAndEvenATurnOffAndOn() {
        val house = House(minutes = 600).apply { bedtime = noon + 30 * minute }
        val tv = Tv(house)
        tv.look()
        tv.run(10 * minute)
        tv.connected = false
        tv.wallOff = -5 * hour
        tv.run(10 * minute)
        // off and on at the plug, with the clock still wrong and no server
        tv.restart(); tv.boot = 2; tv.elapsed = 20_000; tv.uptime = 20_000
        tv.look()
        assertEquals("", tv.count.info!!.viewer)
        assertTrue(tv.count.pickAway("robin"))
        tv.app = show; tv.look()
        tv.run(11 * minute)
        assertTrue(tv.upAt!! <= noon + 30 * minute + 2_000)
    }

    @Test fun midnightIsTheServersWithTheServerAwayToo() {
        val house = House(minutes = 600, at = Instant.parse("2026-12-30T23:50:00Z").toEpochMilli())
        val tv = Tv(house)
        tv.look()
        tv.connected = false
        tv.run(9 * minute + 50_000)
        assertEquals("robin", tv.count.info!!.viewer)
        tv.run(20_000)
        // a new day asks again, as with the server there
        assertEquals("", tv.count.info!!.viewer)
        assertTrue(tv.count.pickAway("robin"))
        tv.app = show
        tv.run(5 * minute)
        tv.connect()
        tv.count.report(tv.now()); tv.tell()
        assertEquals(600.0, house.used["robin" to "2026-12-30"]!!.toDouble(), 5.0)
        assertEquals(300.0, house.used["robin" to "2026-12-31"]!!.toDouble(), 5.0)
    }

    @Test fun wakingAsksWhosWatchingEvenBeforeTheWifiIsBack() {
        val house = House().apply { viewer = KidTimeLogic.ADULT }
        val tv = Tv(house)
        tv.app = show
        assertEquals(KidVerdict.FREE, tv.look().verdict)
        // the grown-up puts it to sleep; a kid wakes it, and the connection comes back later
        tv.connected = false
        tv.awake = false; tv.pass(1_500); tv.look()
        tv.pass(2 * minute); tv.awake = true
        val woken = tv.look()
        assertTrue(woken.asked)
        assertEquals(KidVerdict.WHO, woken.verdict)
        // connecting again brings the server's old answer: it doesn't hand the TV back
        tv.pass(4_000); tv.connect()
        assertEquals("", tv.count.info!!.viewer)
        assertEquals("", house.viewer)
        assertEquals(KidVerdict.WHO, tv.look().verdict)
        // and picking goes on as ever
        house.viewer = "sky"; tv.count.onBlock(house.block(), tv.now(), live = true)
        assertEquals("sky", tv.count.info!!.viewer)
    }

    @Test fun everyWayOfWakingIsWaking() {
        fun tv(before: Tv.() -> Unit): Boolean {
            val t = Tv(House()); t.look(); t.pass(1_500); t.look(); t.before(); return t.look().asked
        }
        assertFalse(tv { pass(1_500) })
        assertFalse(tv { pass(9_000) })                                    // a stall is not a sleep
        assertTrue(tv { pass(90_000, asleep = true) })                     // deep sleep, never seen going
        assertTrue(tv { pass(KidTimeLogic.ASLEEP_GAP_MS) })
        assertTrue(tv { boot = 2; elapsed = 30_000; uptime = 30_000 })     // off and on at the plug
        assertTrue(tv { restart(); boot = 2; elapsed = 900_000; uptime = 900_000 })
        assertFalse(tv { restart(); pass(8_000) })                         // the app alone starting again
        // the TV switched off by its own remote, with the box still on
        assertTrue(tv { display = "off"; look(); pass(61_000); look(); display = "on" })
        assertFalse(tv { display = "off"; look(); pass(3_000); look(); display = "on" })   // a new refresh rate
        assertFalse(tv { display = "on" })
    }

    @Test fun asleepNothingCounts() {
        val tv = Tv(House())
        tv.look(); tv.run(minute)
        val left = tv.count.leftS(tv.now(), "robin")!!
        tv.awake = false
        tv.run(hour)
        assertEquals(left.toDouble(), tv.count.leftS(tv.now(), "robin")!!.toDouble(), 2.0)
    }

    @Test fun aKidPickedWithTheServerAwayCountsAsThemAndIsToldLater() {
        val house = House().apply { skyPin = true }
        val tv = Tv(house)
        tv.look(); tv.run(5 * minute)
        tv.connected = false
        tv.count.ask()
        // Sky has a PIN, which nobody here can check
        assertFalse(tv.count.pickAway("sky"))
        assertEquals("", tv.count.info!!.viewer)
        assertTrue(tv.count.pickAway("robin"))
        // picked again, Robin has what Robin had left: not the hour back
        assertEquals(55 * 60.0, tv.count.leftS(tv.now())!!.toDouble(), 2.0)
        tv.run(5 * minute)
        house.viewer = KidTimeLogic.ADULT
        tv.connect()
        assertEquals("robin", house.viewer)
        assertEquals("robin", tv.count.info!!.viewer)
    }

    @Test fun anotherKidPickedOfflineLeavesTheFirstOnesMinutesTheirs() {
        val house = House(); val tv = Tv(house)
        tv.look()
        tv.connected = false
        tv.run(10 * minute)
        assertTrue(tv.count.pickAway("sky"))
        assertEquals(3600L, tv.count.leftS(tv.now()))
        assertEquals(50 * 60.0, tv.count.leftS(tv.now(), "robin")!!.toDouble(), 2.0)
        tv.run(3 * minute)
        tv.connect()
        tv.count.report(tv.now()); tv.tell()
        assertEquals(600.0, house.used["robin" to "2026-12-30"]!!.toDouble(), 2.0)
        assertEquals(180.0, house.used["sky" to "2026-12-30"]!!.toDouble(), 3.0)
    }

    @Test fun minutesAddedBringTheHeadsUpAgainBeforeTheNewEnd() {
        val house = House(minutes = 10); val tv = Tv(house)
        tv.look()
        tv.run(7 * minute)
        assertEquals(1, tv.warnings)
        house.minutes = 25
        tv.count.onBlock(house.block(), tv.now(), live = true)
        tv.run(10 * minute)
        assertEquals(1, tv.warnings)
        tv.run(4 * minute)
        assertEquals(2, tv.warnings)
    }

    @Test fun aServerThatWantsAPinAfterAllIsAskedAgainWithIt() {
        val tv = Tv(House())
        tv.connected = false
        assertTrue(tv.count.pickAway("sky"))
        tv.count.onResult("viewer", "pick", false, "pin_required")
        assertEquals("", tv.count.info!!.viewer)
        assertEquals(listOf("ask"), tv.count.owed().map { it.op })
    }

    @Test fun anOlderBuildsKeptCountIsTakenOver() {
        val count = KidTimeCount { "x" }
        val block = House().block()
        count.restore(KidTimeSaved(block, mapOf("2026-12-30" to 45_000L), unconfirmed_s = 60))
        assertEquals(3600 - 60 - 45L, count.leftS(KidNow(1, 1, noon)))
        assertNull(count.leftS(KidNow(1, 1, noon), "nobody"))
    }

    // --- what the app in front is ---------------------------------------------------------

    @Test fun theAppInFrontIsSeenAfterTheClockIsSetBack() {
        val seen = AppFront()
        assertEquals(noon - AppFront.FIRST_MS, seen.from(noon))
        // the next read starts a little before the last: an event written down late is not missed
        assertEquals(noon - AppFront.OVERLAP_MS, seen.from(noon + 1_500))
        // the clock set back a day: what happens now is older than what was read, and still read
        val back = noon - 24 * hour
        assertTrue(seen.from(back) < back)
        assertEquals(back - AppFront.OVERLAP_MS, seen.from(back + 1_500))
    }

    @Test fun aPictureInTheCornerIsStillOnScreen() {
        val seen = AppFront()
        seen.note(show, "Player", 1); seen.note(show, "Player", 2); seen.note(own, "HomeActivity", 1)
        assertEquals(own, seen.front)
        assertEquals(setOf(show), seen.behind())
        val info = House().block()
        val verdict = { app: String -> KidTimeLogic.verdict(info, app, own, 600) }
        // Home in front with the show in the corner: the show is what counts
        assertEquals(show, KidTimeLogic.watched(own, show, verdict))
        assertEquals(own, KidTimeLogic.watched(own, "", verdict))
        assertEquals("com.example.other", KidTimeLogic.watched("com.example.other", show, verdict))
        seen.note(show, "Player", 23)
        assertEquals(emptySet<String>(), seen.behind())
    }

    // --- what is told to be quiet ---------------------------------------------------------

    @Test fun whatAKidMayNotWatchIsNotHeardEither() {
        val cast = "com.example.cast"
        val locked = { app: String -> if (app == "org.example.reading") KidVerdict.FREE else KidVerdict.TIME_UP }
        fun hush(playing: List<String>, from: String = show, kid: Boolean = true, music: Boolean = false) =
            KidTimeLogic.hush(playing, from, kid, music, setOf(cast), locked)
        assertEquals(listOf(show, "com.example.music"), hush(listOf(show, "com.example.music", "org.example.reading")))
        // nobody picked: only the app the TV came home from, never the house's own music
        assertEquals(listOf(show), hush(listOf(show, "com.example.music"), kid = false))
        assertEquals(emptyList<String>(), hush(listOf(cast), music = true))
        assertEquals(listOf(cast), hush(listOf(cast)))
    }

    @Test fun settingsAreAGrownUpsWhereAKidHasLimits() {
        val settings = KidTimeLogic.SETTINGS.first()
        val robin = House().block()
        assertEquals(KidVerdict.BLOCKED, KidTimeLogic.verdict(robin, settings, own, 600))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(robin.copy(viewer = KidTimeLogic.ADULT), settings, own, 600))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(robin.copy(people = listOf(KidDay(id = "robin"))), settings, own, 600))
        // nobody picked: who's watching first, unless the server is away, when no PIN can be
        // checked and the Wi-Fi may be what needs fixing
        val nobody = robin.copy(viewer = "")
        assertEquals(KidVerdict.WHO, KidTimeLogic.verdict(nobody, settings, own, 0))
        assertEquals(KidVerdict.FREE, KidTimeLogic.verdict(nobody, settings, own, 0, connected = false))
        assertEquals(KidVerdict.WHO, KidTimeLogic.verdict(nobody, show, own, 0, connected = false))
    }

    @Test fun aReasonThatHasPassedLeavesTheScreen() {
        val robin = KidDay(id = "robin", limited = true)
        assertTrue(KidTimeLogic.passed(KidVerdict.TIME_UP, robin, 900))
        assertFalse(KidTimeLogic.passed(KidVerdict.TIME_UP, robin, 0))
        assertFalse(KidTimeLogic.passed(KidVerdict.CHORES_FIRST, robin.copy(gate_open = false), 900))
        assertTrue(KidTimeLogic.passed(KidVerdict.CHORES_FIRST, robin, 900))
        assertFalse(KidTimeLogic.passed(KidVerdict.BLOCKED, robin, 900))
        assertFalse(KidTimeLogic.passed(null, robin, 900))
    }
}
