package app.homeframe.tv

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The house guide's data (Guide.kt): what the server sends, and the page a command names. */
class GuideTest {
    private val json = Json { ignoreUnknownKeys = true }
    private fun answer(s: String): JsonObject = json.parseToJsonElement(s).jsonObject

    private val pages = listOf(GuideEntry("house/index.md", "Welcome"), GuideEntry("house/leaks.md", "Water leaks and floods"),
        GuideEntry("house/water-leaks.md", "When it is wet"), GuideEntry("house/heating.md", "Heating"))

    @Test fun thePagesAreReadAndANoIsNotAnEmptyGuide() {
        val read = Guide.entries(answer("""{"ok":true,"title":"Our house","pages":[
            {"id":"a.md","title":"A","depth":0},{"id":"b/c.md","title":"C","depth":1},{"title":"no id"},{"id":"a.md","title":"twice"}]}"""))
        assertEquals(listOf(GuideEntry("a.md", "A"), GuideEntry("b/c.md", "C", 1)), read)
        assertEquals(emptyList<GuideEntry>(), Guide.entries(answer("""{"ok":true,"pages":[]}""")))
        assertNull(Guide.entries(answer("""{"ok":false,"error":"not allowed"}""")))
        assertNull(Guide.entries(null))
    }

    @Test fun aPageIsItsBlocksAndLinks() {
        val p = Guide.page(answer("""{"ok":true,"page":{"id":"a.md","title":"A","blocks":[
            {"kind":"heading","level":2,"runs":[{"text":"What to do"}]},
            {"kind":"item","mark":"1.","depth":9,"runs":[{"text":"Turn the "},{"text":"valve","bold":true}]},
            {"kind":"text","runs":[]},{"kind":"later","runs":[{"text":"still read"}]}],
            "links":[{"page":"b.md","label":"B"},{"label":"nowhere"}]}}"""))!!
        assertEquals(listOf("heading", "item", "later"), p.blocks.map { it.kind })
        assertEquals(2, p.blocks[0].level)
        assertEquals(3, p.blocks[1].depth)
        assertEquals(listOf(GuideRun("Turn the "), GuideRun("valve", true)), p.blocks[1].runs)
        assertEquals(listOf(GuideLink("b.md", "B")), p.links)
        assertNull(Guide.page(answer("""{"ok":false}""")))
        assertNull(Guide.page(answer("""{"ok":true}""")))
    }

    @Test fun aCommandNamesAPageByTitleFileOrPartOfATitle() {
        assertEquals("house/heating.md", Guide.find(pages, "HEATING")?.id)
        assertEquals("house/water-leaks.md", Guide.find(pages, "water leaks")?.id)      // a file's name before part of a title
        assertEquals("house/water-leaks.md", Guide.find(pages, "water-leaks.md")?.id)
        assertEquals("house/heating.md", Guide.find(pages, "house/heating")?.id)
        assertEquals("house/leaks.md", Guide.find(pages, "floods")?.id)
        assertNull(Guide.find(pages, "roof"))
        assertNull(Guide.find(pages, null))
        assertNull(Guide.find(pages, " "))
    }

    @Test fun showGuideOpensItsScreenAndWaitsWhileSomethingPlays() {
        assertEquals("guide", ScreenCommands.screenFor("show_guide"))
        assertEquals("HomeActivity", ScreenCommands.expectedActivity("show_guide"))
        assertTrue("show_guide" in ScreenCommands.YANKS)
    }

    @Test fun nothingAskedForMeansNoAccessUntilTheServerSaysSo() = assertEquals(false, MusicAccess().guide)
}
