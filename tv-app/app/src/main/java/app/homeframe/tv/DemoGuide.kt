package app.homeframe.tv

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** The demo house's guide (Guide.kt): four short pages, in the shape backend house_guide/ sends. */
object DemoGuide {
    private class Page(val id: String, val title: String, val blocks: List<JsonObject>, val links: List<String> = emptyList(), val depth: Int = 0)

    private val pages = listOf(
        Page("house/index.md", "Welcome", listOf(
            text("How things work in this house, in plain words."),
            heading("Where to start"),
            item("Lights and heating are on the screen by the kitchen door."),
            item("If water is where it should not be, open ", "Water leaks", "."),
        ), listOf("house/water-leaks.md", "house/heating.md")),
        Page("house/heating.md", "Heating", listOf(
            text("The house keeps itself at ", "70°", " in the day and cooler at night."),
            item("To change it, use the thermostat on the TV or in the hall."),
            item("It goes back to its own plan at the next change."),
        )),
        Page("house/water-leaks.md", "Water leaks", listOf(
            text("A sensor sounds and the TV says where it is wet."),
            heading("What to do"),
            step(1, "Turn the ", "main valve", " a quarter turn. It is under the kitchen sink."),
            step(2, "Mop up around the sensor, so it stops."),
            step(3, "Tell the rest of the house."),
            heading("What the house does by itself"),
            item("It closes the washing machine's valve."),
            item("It sends everyone a message."),
            heading("Afterwards"),
            text("Open the main valve slowly, and look under the sink again after ten minutes."),
            text("The sensors run on a small battery. The house says when one is low."),
        ), listOf("house/index.md")),
        Page("house/wifi.md", "Guest wifi", listOf(text("The code to scan is on the fridge."))),
    )

    fun contents(): JsonObject = buildJsonObject {
        put("title", "Our house")
        put("pages", JsonArray(pages.map { p -> buildJsonObject { put("id", p.id); put("title", p.title); put("depth", p.depth) } }))
    }

    fun page(id: String): JsonObject? = pages.firstOrNull { it.id == id }?.let { p ->
        buildJsonObject {
            put("page", buildJsonObject {
                put("id", p.id); put("title", p.title); put("blocks", JsonArray(p.blocks))
                put("links", JsonArray(p.links.mapNotNull { to -> pages.firstOrNull { it.id == to } }
                    .map { buildJsonObject { put("page", it.id); put("label", it.title) } }))
            })
        }
    }

    /** Every second piece of [words] is bold. */
    private fun block(kind: String, words: Array<out String>, more: kotlinx.serialization.json.JsonObjectBuilder.() -> Unit = {}) = buildJsonObject {
        put("kind", kind); more()
        put("runs", JsonArray(words.mapIndexed { i, w -> buildJsonObject { put("text", w); if (i % 2 == 1) put("bold", true) } }))
    }
    private fun text(vararg words: String) = block("text", words)
    private fun heading(words: String) = block("heading", arrayOf(words)) { put("level", 2) }
    private fun item(vararg words: String) = block("item", words) { put("mark", "•"); put("depth", 0) }
    private fun step(n: Int, vararg words: String) = block("item", words) { put("mark", "$n."); put("depth", 0) }
}
