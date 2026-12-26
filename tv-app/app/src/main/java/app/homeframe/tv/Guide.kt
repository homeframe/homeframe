package app.homeframe.tv

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull

/**
 * The house guide's data, without Android in the way (unit-tested): the house's own pages,
 * kept in Homedocs and read by the server (backend house_guide/), which sends a page as plain
 * blocks, so the app needs no browser. Asked over the TV's socket like the lists page
 * (`tv_guide`, `tv_guide_page`, backend tv/ha_proxy.py); a Guest or Kid TV is sent it
 * only where the house allows that.
 */
data class GuideEntry(val id: String, val title: String, val depth: Int = 0)
data class GuideRun(val text: String, val bold: Boolean = false)
/** [kind] is heading, text or item; a kind this app does not know is drawn as text. */
data class GuideBlock(val kind: String, val runs: List<GuideRun>, val level: Int = 1, val mark: String = "", val depth: Int = 0)
data class GuideLink(val page: String, val label: String)
data class GuidePage(val id: String, val title: String, val blocks: List<GuideBlock>, val links: List<GuideLink>)

object Guide {
    /** The pages in a `tv_answer` to `tv_guide`; null when the server said no or did not answer. */
    fun entries(answer: JsonObject?): List<GuideEntry>? {
        if (!ok(answer)) return null
        return answer!!.list("pages").map { GuideEntry(it.str("id") ?: "", it.str("title") ?: "", it.int("depth") ?: 0) }
            .filter { it.id.isNotEmpty() && it.title.isNotEmpty() }.distinctBy { it.id }
    }

    /** The page in a `tv_answer` to `tv_guide_page`; null when it could not be read. */
    fun page(answer: JsonObject?): GuidePage? {
        if (!ok(answer)) return null
        val p = answer!!["page"] as? JsonObject ?: return null
        return GuidePage(p.str("id") ?: return null, p.str("title") ?: "",
            p.list("blocks").map { b ->
                GuideBlock(b.str("kind") ?: "text",
                    b.list("runs").map { GuideRun(it.str("text") ?: "", (it["bold"] as? JsonPrimitive)?.booleanOrNull == true) }.filter { it.text.isNotEmpty() },
                    b.int("level") ?: 1, b.str("mark") ?: "", (b.int("depth") ?: 0).coerceIn(0, 3))
            }.filter { it.runs.isNotEmpty() },
            p.list("links").mapNotNull { GuideLink(it.str("page") ?: return@mapNotNull null, it.str("label") ?: return@mapNotNull null) })
    }

    /** The page [wanted] names ("water leaks"): its title, then its file's name, then a title that
     *  holds the words; null when none was asked for or none has that name. */
    fun find(pages: List<GuideEntry>, wanted: String?): GuideEntry? {
        val w = words(wanted.orEmpty().removeSuffix(".md"))
        if (w.isEmpty()) return null
        return pages.firstOrNull { words(it.title) == w }
            ?: pages.firstOrNull { words(it.id.removeSuffix(".md")) == w || words(it.id.removeSuffix(".md").substringAfterLast('/')) == w }
            ?: pages.firstOrNull { words(it.title).contains(w) }
    }

    private fun words(s: String) = s.lowercase().split(Regex("[\\s_-]+")).filter { it.isNotEmpty() }.joinToString(" ")

    /** The page the next `show_guide` asks for (HubService), taken by the page. */
    @Volatile var wanted: String? = null
    /** Counts each `show_guide`: an open guide is read again and opens the page asked for. */
    val asked = MutableStateFlow(0)

    fun ask(page: String?) { wanted = page; asked.value++ }

    private fun ok(answer: JsonObject?) = (answer?.get("ok") as? JsonPrimitive)?.booleanOrNull == true
    private fun JsonObject.str(k: String): String? = (this[k] as? JsonPrimitive)?.contentOrNull
    private fun JsonObject.int(k: String): Int? = (this[k] as? JsonPrimitive)?.intOrNull
    private fun JsonObject.list(k: String): List<JsonObject> = (this[k] as? JsonArray).orEmpty().filterIsInstance<JsonObject>()
}
