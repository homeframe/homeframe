package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Sports on the home screen's info card (#311, Sports.kt): the server's answer (backend sports/tv.py), worded. */
class SportsTest {
    private val w = ResWords()
    private val clock = { t: java.time.ZonedDateTime -> "%d:%02d".format(t.hour, t.minute) }
    private val pats = SportsGame(key = "nfl-17", team = "Patriots", opponent = "NYJ", home = false, state = "pre",
        start = "2026-12-27T18:00:00Z", network = "CBS")

    @Test fun beforeTheGameTheStartOnTheHousesClockAndWhereItIsOn() {
        assertEquals("Patriots at NYJ · 10:00 · CBS", Sports.line(pats, "America/Los_Angeles", w, clock)?.text)
        assertEquals("Patriots at NYJ · 13:00 · CBS", Sports.line(pats, "America/New_York", w, clock)?.text)
        assertEquals("Patriots at NYJ · time TBD", Sports.line(pats.copy(time_known = false, network = null), null, w, clock)?.text)
        assertEquals("Patriots at NYJ · Wild Card · 10:00 · CBS", Sports.line(pats.copy(round = "Wild Card"), "America/Los_Angeles", w, clock)?.text)
    }

    @Test fun whileItIsOnTheScoreAndTheClockAndAfterTheFinal() {
        val live = pats.copy(state = "in", score = SportsScore("17", "10"), status = "8:12 - 3rd")
        assertEquals("Patriots at NYJ 17–10 · 8:12 - 3rd", Sports.line(live, null, w, clock)?.text)
        val kraken = SportsGame(team = "Kraken", opponent = "PHI", home = true, state = "post", score = SportsScore("2", "1"), start = "2026-12-23T03:00:00Z")
        assertEquals("Kraken vs PHI · final, 2–1", Sports.line(kraken, null, w, clock)?.text)
    }

    @Test fun readsTheServersAnswerAndNothingFromNothing() {
        val a = Sports.parse("""{"teams":[{"key":"nfl-17","team":"Patriots","opponent":"NYJ","home":false,"state":"pre","score":null,
            "status":null,"start":"2026-12-27T18:00:00Z","time_known":true,"network":"CBS","round":null,"extra":1}],"ask_again":30,"zone":"America/Los_Angeles"}""")
        assertEquals(listOf("nfl-17"), a?.teams?.map { it.key })
        assertEquals(30L, Sports.waitSeconds(a))
        assertEquals(900L, Sports.waitSeconds(a?.copy(ask_again = 86400)))
        assertNull(Sports.parse("not json"))
        assertEquals(emptyList<InfoPanel.Line>(), Sports.lines(SportsToday(), w))
        assertNull(Sports.line(SportsGame(state = "pre"), null, w, clock))
    }

    @Test fun aTvCanHideTheSportsLine() {
        assertEquals(true, json.decodeFromString(TvConfig.serializer(), "{}").show_sports)
        assertEquals(false, json.decodeFromString(TvConfig.serializer(), """{"show_sports":false}""").show_sports)
    }
}
