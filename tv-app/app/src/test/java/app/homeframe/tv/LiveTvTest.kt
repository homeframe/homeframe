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
       "logo":"http://tunarr.test:8000/images/uploads/a.png",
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
        assertEquals("1", first.number)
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

    @Test fun `a channel's logo is the server's address for it, or none`() {
        val list = LiveTv.parse(body)
        assertEquals("http://tunarr.test:8000/images/uploads/a.png", list[0].logo)
        assertEquals("", list[1].logo)
    }

    @Test fun `a channel with no logo wears its initials`() {
        assertEquals("CT", LiveTv.monogram("Comedy TV"))
        assertEquals("SF", LiveTv.monogram("Sci-Fi & Fantasy"))
        assertEquals("TM", LiveTv.monogram("Thrillers & Mystery"))
        assertEquals("D", LiveTv.monogram("Drama"))
        assertEquals("AS", LiveTv.monogram("always sunny"))
        assertEquals("7", LiveTv.monogram("—", "7"))
        assertEquals("·", LiveTv.monogram(""))
    }

    @Test fun `watching a channel is reported as playing what is on`() {
        val list = LiveTv.parse(body)
        val r = LiveTv.report(list[0], "a", "Live TV", 1000)
        assertEquals("Live TV", r.appName)
        assertEquals("The Lighthouse Keepers", r.title)
        assertEquals("Harbor Lights", r.subtitle)
        // past the end of what was on: the next program, before the next read
        assertEquals("The Lighthouse Keepers", LiveTv.report(list[0], "a", "Live TV", 2500).title)
        // a channel the list no longer has: its id, nothing more
        assertEquals("gone", LiveTv.report(null, "gone", "Live TV", 0).title)
        // a break with no title: the channel's name
        assertEquals("Comet TV", LiveTv.report(list[2], "c", "Live TV", 100).title)
    }

    @Test fun `the guide grid, each channel's programs placed in the next hours`() {
        val g = LiveTv.parseGuide("""
        {"configured":true,"start":0,"end":10800000,"now":600000,"channels":[
          {"id":"a","number":1,"name":"Harbor Lights","stream":"s","programs":[
            {"kind":"content","title":"Second","start":1800000,"stop":5400000},
            {"kind":"content","title":"First","start":-600000,"stop":1800000}]},
          {"id":"b","name":"Comet TV","programs":[]},
          {"name":"No id"}
        ]}""".trimIndent())
        assertNotNull(g)
        g!!
        assertEquals(listOf("a", "b"), g.rows.map { it.channel.id })
        assertEquals(listOf("First", "Second"), g.rows[0].programs.map { it.title })
        assertEquals(6, LiveTv.halfHours(g).size)
        // started before the grid: drawn from its left edge
        assertEquals(0f to 1f / 6, LiveTv.span(g, g.rows[0].programs[0]))
        val (x, w) = LiveTv.span(g, g.rows[0].programs[1])
        assertEquals(1f / 6, x, 1e-6f); assertEquals(2f / 6, w, 1e-6f)
        assertNull(LiveTv.parseGuide("not json"))
        assertNull(LiveTv.parseGuide("""{"start":5,"end":5,"channels":[]}"""))
    }

    private val withAntenna = """
    {"configured":true,"channels":[{"id":"t1","number":1,"name":"Harbor Lights"}],"groups":[
      {"id":"antenna","configured":true,"channels":[
        {"id":"antenna:7.1","source":"antenna","number":"7.1","name":"KCCC","affiliate":"CBS","stream":"http://tuner/auto/v7.1",
         "now":{"kind":"content","title":"Evening News","start":0,"stop":1800000},"next":null},
        {"id":"antenna:13.1","source":"antenna","number":"13.1","name":"KDDD","affiliate":"FOX","now":null,"next":null}]},
      {"id":"tunarr","configured":true,"channels":[{"id":"t1","source":"tunarr","number":1,"name":"Harbor Lights","now":{},"next":{}}]},
      {"id":"later","configured":false,"channels":[{"id":"x","name":"X"}]}
    ]}""".trimIndent()

    @Test fun `channel groups in the server's order, the antenna first, numbers as sent`() {
        val groups = LiveTv.parseGroups(withAntenna)
        assertEquals(listOf("antenna", "tunarr"), groups.map { it.id })
        val news = groups[0].channels[0]
        assertEquals("7.1", news.number); assertEquals("CBS", news.affiliate); assertEquals("antenna", news.source)
        assertEquals("Evening News", news.now?.title); assertNull(news.next)
        assertEquals("1", groups[1].channels[0].number)
        assertEquals("tunarr", groups[1].channels[0].source)
        assertEquals(listOf("antenna:7.1", "antenna:13.1", "t1"), LiveTv.parse(withAntenna).map { it.id })
        // a server from before the antenna: its channels are Tunarr's, one group
        val old = LiveTv.parseGroups("""{"configured":true,"channels":[{"id":"t1","number":1,"name":"Harbor Lights"}]}""")
        assertEquals(listOf("tunarr"), old.map { it.id })
        assertEquals("tunarr", old[0].channels[0].source)
        assertEquals(emptyList<LiveTv.Group>(), LiveTv.parseGroups("""{"configured":false,"channels":[]}"""))
    }

    @Test fun `the guide's rows follow the groups, the antenna with its now and next`() {
        val groups = LiveTv.parseGroups(withAntenna)
        val g = LiveTv.parseGuide("""{"start":0,"end":10800000,"channels":[
          {"id":"t1","number":1,"name":"Harbor Lights","programs":[{"kind":"content","title":"Keepers","start":0,"stop":3600000}]},
          {"id":"t9","number":9,"name":"Not listed","programs":[]}]}""")!!
        val rows = LiveTv.rows(g, groups)
        assertEquals(listOf("antenna:7.1", "antenna:13.1", "t1", "t9"), rows.map { it.channel.id })
        assertEquals(listOf("Evening News"), rows[0].programs.map { it.title })
        assertTrue(rows[1].programs.isEmpty())
        assertEquals("FOX", rows[1].channel.affiliate)
        assertEquals(listOf("Keepers"), rows[2].programs.map { it.title })
        assertEquals(listOf("antenna", "tunarr"), LiveTv.sections(rows).map { it.first })
        assertEquals(2, LiveTv.sections(rows)[0].second.size)
        // Tunarr alone: one run, no headings drawn
        assertEquals(1, LiveTv.sections(LiveTv.rows(g, groups.drop(1))).size)
    }

    @Test fun `the Live TV tile shows where the row would`() {
        assertTrue(LiveTv.tileShown(on = true, anyChannels = true, guest = false))
        assertEquals(false, LiveTv.tileShown(on = false, anyChannels = true, guest = false))
        assertEquals(false, LiveTv.tileShown(on = true, anyChannels = false, guest = false))
        assertEquals(false, LiveTv.tileShown(on = true, anyChannels = true, guest = true))
    }
}
