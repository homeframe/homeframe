package app.homeframe.tv

import java.time.ZoneId
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * The clock faces the TV's screensaver can wear instead of photos (#312), the walls' faces
 * (#308; frontend runtime/clock-faces/): `classic` the time over the date, `big` the time alone
 * and as big as the screen allows, `analog` hands on a dial, `word` the time in words (US
 * English: another language gets `big`), `flip` a card per digit, `night` dim warm ink on black.
 * Drawn by [ClockFaceView], once a minute. Without Android, so it can be tested.
 */
object ClockFaces {
    val FACES = listOf("classic", "big", "analog", "word", "flip", "night")

    /**
     * The face this TV rests on, or null for photos: its own pick ([own]: "photos" or a face)
     * wins, else its screensaver profile's ([profile], "" when that is photos). The word clock
     * is English words: a TV in another language gets big minimal.
     */
    fun pick(own: String, profile: String, language: String): String? {
        val face = when {
            own == "photos" -> return null
            own in FACES -> own
            profile in FACES -> profile
            else -> return null
        }
        return if (face == "word" && !language.lowercase().startsWith("en")) "big" else face
    }

    /** The house's zone where it sent one the TV knows, else the TV's own. */
    fun zone(name: String): ZoneId = runCatching { if (name.isBlank()) null else ZoneId.of(name) }.getOrNull() ?: ZoneId.systemDefault()

    /** The hands' angles in degrees from twelve: the hour hand moves with the minutes. */
    fun handAngles(hour: Int, minute: Int): Pair<Float, Float> = ((hour % 12) + minute / 60f) * 30f to minute * 6f

    data class Words(val lead: String, val words: String, val period: String)

    private val HOURS = listOf("twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven")
    private val MINUTES = mapOf(5 to "five", 10 to "ten", 15 to "quarter", 20 to "twenty", 25 to "twenty-five", 30 to "half")

    /** "It's" "quarter to eleven" "in the morning", to the nearest five minutes (word.js `timeInWords`). */
    fun inWords(hour: Int, minute: Int): Words {
        var rounded = Math.round(minute / 5f) * 5
        var h = hour
        if (rounded == 60) { rounded = 0; h = (h + 1) % 24 }
        val named = if (rounded > 30) (h + 1) % 24 else h
        val name = HOURS[named % 12]
        val lead = "It’s"
        val words = when {
            rounded == 0 && named == 0 -> return Words(lead, "midnight", "")
            rounded == 0 && named == 12 -> return Words(lead, "noon", "")
            rounded == 0 -> "$name o’clock"
            rounded <= 30 -> "${MINUTES[rounded]} past $name"
            else -> "${MINUTES[60 - rounded]} to $name"
        }
        return Words(lead, words, periodOf(named, rounded))
    }

    /** Morning until noon, afternoon until five, evening until nine, then night. */
    private fun periodOf(hour: Int, minute: Int): String {
        val at = (hour + (if (minute > 30) -1 else 0) + 24) % 24
        return when (at) {
            in 5..11 -> "in the morning"
            in 12..16 -> "in the afternoon"
            in 17..20 -> "in the evening"
            else -> "at night"
        }
    }

    /**
     * Burn-in: where the face sits [minutes] after the hour, as a share of the screen (-1..1 of
     * [DRIFT] each way). A small slow wander, a new place each minute and none twice in a row,
     * so no pixel holds the same digit edge for long; never a jump across the screen.
     */
    fun drift(minutes: Long): Pair<Float, Float> {
        val t = minutes.toDouble()
        return (sin(t * 2 * PI / 37) * DRIFT).toFloat() to (cos(t * 2 * PI / 53) * DRIFT).toFloat()
    }

    /** How far the face wanders, as a share of the screen's width and height. */
    const val DRIFT = 0.035f

    /** The digits that changed between two times ("9:59" to "10:00" is a new shape: all of them). */
    fun turned(before: String, after: String): Set<Int> =
        if (before.length != after.length) emptySet() else after.indices.filter { after[it] != before[it] && after[it].isDigit() }.toSet()
}
