package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId
import java.time.ZonedDateTime

/** The Live TV row (#310): the server's channels, now and next, and changing channel. */
class LiveTvTest {
    // As GET /api/tv/live answers (backend tunarr/service.py), with made-up channels.
    private val body = """
    {"configured":true,"now":1000,"read_at":1,"error":"","channels":[
      {"id":"a","number":1,"name":"Harbor Lights","group":"","stream":"http://tunarr.test:8000/stream/channels/a.m3u8",
       "now":{"kind":"content","type":"episode","title":"The Lighthouse Keepers","subtitle":"The Long Tide","season":2,"episode":3,"start":0,"stop":2000},
       "next":{"kind":"content","type":"episode","title":"The Lighthouse Keepers","subtitle":"Fog Warning","season":2,"episode":4,"start":2000,"stop":4000}},
      {"id":"b","number":2,"name":"Saturday Matinee","stream":"http://tunarr.test:8000/stream/channels/b.m3u8",
       "now":{"kind":"content","type":"movie","title":"The Paper Kite","subtitle":"","year":1961,"start":500,"stop":1500},"next":null},
      {"id":"c","number":null,"name":"Comet TV","now":{"kind":"flex","title":"","subtitle":"","start":0,"stop":3000},"next":null},
      {"number":4,"name":"No id"}
    ]}
    """.trimIndent()

    @Test fun `the server's channels, with now and next and the stream`() {
        val list = LiveTv.parse(body)
        assertEquals(listOf("a", "b", "c"), list.map { it.id })
        val first = list[0]
        assertEquals(1, first.number)
        assertEquals("The Lighthouse Keepers", first.now?.title)
        assertEquals("Fog Warning", first.next?.subtitle)
        assertEquals("http://tunarr.test:8000/stream/channels/a.m3u8", first.stream)
        assertNull(list[1].next)
        assertNull(list[2].number)
        assertEquals("flex", list[2].now?.kind)
    }

    @Test fun `an answer that is not one is no channels`() {
        assertTrue(LiveTv.parse("<html>").isEmpty())
        assertTrue(LiveTv.parse("""{"configured":false,"channels":[]}""").isEmpty())
    }

    @Test fun `the progress bar is how far through the program it is`() {
        val p = LiveTv.parse(body)[0].now
        assertEquals(0.5f, LiveTv.progress(p, 1000), 0.001f)
        assertEquals(0f, LiveTv.progress(p, -10), 0f)
        assertEquals(1f, LiveTv.progress(p, 9000), 0f)
        assertEquals(0f, LiveTv.progress(null, 1000), 0f)
    }

    @Test fun `up and down change channel and wrap round`() {
        val list = LiveTv.parse(body)
        assertEquals("b", LiveTv.step(list, "a", 1)?.id)
        assertEquals("c", LiveTv.step(list, "a", -1)?.id)
        assertEquals("a", LiveTv.step(list, "c", 1)?.id)
        assertEquals("b", LiveTv.step(list, "gone", 1)?.id)
        assertNull(LiveTv.step(emptyList(), "a", 1))
    }

    @Test fun `a program that ended moves next up until the next read`() {
        val list = LiveTv.at(LiveTv.parse(body), 2500)
        assertEquals("Fog Warning", list[0].now?.subtitle)
        assertNull(list[0].next)
        // nothing after it known: it stays until the row reads again
        assertEquals("The Paper Kite", list[1].now?.title)
    }

    @Test fun `the row reads again just after a program ends, or in a minute`() {
        val list = LiveTv.parse(body)
        assertEquals(5_000L, LiveTv.nextRead(list, 1000))       // never sooner than five seconds
        assertEquals(60_000L, LiveTv.nextRead(emptyList(), 1000))
        val later = listOf(list[0].copy(now = list[0].now!!.copy(stop = 1000 + 30_000)))
        assertEquals(32_000L, LiveTv.nextRead(later, 1000))
    }

    @Test fun `a program's details say its episode, else its year`() {
        val (ep, film) = LiveTv.parse(body).let { it[0].now!! to it[1].now!! }
        assertEquals("S2 · E3 · The Long Tide", LiveTv.detail(ep, "S2 · E3"))
        assertEquals("1961", LiveTv.detail(film, null))
    }

    @Test fun `the demo house always has something on now and next`() {
        val zone = ZoneId.of("America/Chicago")
        val now = ZonedDateTime.of(2027, 3, 10, 21, 7, 0, 0, zone).toInstant().toEpochMilli()
        val house = DemoHouse("""{"schema":1,"captured_at":"2026-12-01T00:36:28+00:00"}""", zone) { now }
        val list = LiveTv.parse(house.liveTv())
        assertEquals(listOf("Harbor Lights", "Saturday Matinee", "Night Owl Theater", "Comet TV"), list.map { it.name })
        for (c in list) {
            assertNotNull(c.now)
            val on = c.now!!
            assertTrue("${c.name} is on now", on.start <= now && now < on.stop)
            assertEquals(on.stop, c.next?.start)
        }
    }
}
