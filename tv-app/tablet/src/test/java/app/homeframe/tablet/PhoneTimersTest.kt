package app.homeframe.tablet

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** The house's timers on someone's own phone (#400, PhoneTimers.kt). */
class PhoneTimersTest {
    private fun parse(text: String, at: Long = 50_000_000L) =
        TimerPolicy.parse(Json.parseToJsonElement(text).jsonObject, at) { "${it / 60} min" }

    private val pasta = PhoneTimer("a1", "Pasta", TimerPolicy.RUNNING, 1_000_000L, 300, mine = true, add = true, pause = true, stop = true)

    @Test fun `a timer's end is on this phone's clock, its name the time when it has none`() {
        val (timers, now) = parse("""{"now":1000.0,"timers":[
            {"id":"a1","label":"","recipe":"Carbonara","seconds":600,"state":"running","ends_at":1300.5,"remaining":300,"mine":true,"add":true,"pause":true,"stop":true},
            {"id":"timer.oven","label":"Oven","recipe":"","seconds":60,"state":"paused","ends_at":null,"remaining":42,"mine":false,"add":false,"pause":true,"stop":false},
            {"id":"x","state":"odd"},{"id":"y","state":"running","ends_at":null}]}""")!!
        assertEquals(1000.0, now, 0.0)
        assertEquals(listOf("a1", "timer.oven"), timers.map { it.id })
        assertEquals("10 min · Carbonara", timers[0].title)
        assertEquals(50_300_500L, timers[0].endsAt)
        assertEquals(42, timers[1].remaining)
        assertTrue(!timers[1].add && timers[1].pause && !timers[1].stop)
        assertNull("an older server says nothing", parse("{}"))
        assertEquals(timers, TimerPolicy.stored(TimerPolicy.store(timers)))
    }

    @Test fun `only those started here until all are asked for`() {
        val theirs = pasta.copy(id = "b2", mine = false)
        assertEquals(listOf(pasta), TimerPolicy.wanted(listOf(pasta, theirs), TimerPolicy.MINE))
        assertEquals(2, TimerPolicy.wanted(listOf(pasta, theirs), TimerPolicy.ALL).size)
        assertTrue(TimerPolicy.wanted(listOf(pasta, theirs), TimerPolicy.OFF).isEmpty())
    }

    @Test fun `the network's time does not move an end, a minute more does`() {
        assertEquals(listOf(pasta), TimerPolicy.settle(listOf(pasta.copy(endsAt = pasta.endsAt + 400)), listOf(pasta)))
        assertEquals(pasta.endsAt + 60_000, TimerPolicy.settle(listOf(pasta.copy(endsAt = pasta.endsAt + 60_000)), listOf(pasta))[0].endsAt)
    }

    @Test fun `at the end the house is believed, and without it the phone says it can't be sure`() {
        val now = pasta.endsAt
        fun ring(heard: List<PhoneTimer>?, was: PhoneTimer = pasta) = TimerPolicy.ring(was, heard, now)
        assertEquals(TimerPolicy.Ring.UNSURE, ring(null))
        assertEquals(TimerPolicy.Ring.SURE, ring(listOf(pasta.copy(state = TimerPolicy.DONE))))
        assertEquals("the house is a moment behind", TimerPolicy.Ring.SURE, ring(listOf(pasta.copy(endsAt = now + 900))))
        assertEquals("stopped at home", TimerPolicy.Ring.NO, ring(emptyList()))
        assertEquals("a minute more", TimerPolicy.Ring.NO, ring(listOf(pasta.copy(endsAt = now + 60_000))))
        assertEquals(TimerPolicy.Ring.NO, ring(listOf(pasta.copy(state = TimerPolicy.PAUSED))))
        val oven = pasta.copy(id = "timer.oven")
        assertEquals("gone is all Home Assistant says, ended or stopped", TimerPolicy.Ring.UNSURE, ring(emptyList(), oven))
    }

    @Test fun `no other app may press a timer, and Play needs no new alarm permission`() {
        val manifest = File("src/main/AndroidManifest.xml").readText()
        assertTrue(Regex("""<receiver android:name="\.TimerReceiver" android:exported="false" />""").containsMatchIn(manifest))
        val play = File("src/play/AndroidManifest.xml").readText()
        assertTrue(Regex("""USE_EXACT_ALARM" tools:node="remove"""").containsMatchIn(play))
    }
}
