package app.homeframe.tablet

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.float
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.long
import kotlinx.serialization.json.contentOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Hand gestures (#241): the recorded hands in src/test/resources/gestures are what the
 * recognizer gives for a frame (its best category and score, the 21 landmarks), made by
 * placing a hand's landmarks around a palm and moving it, frame by frame, at 4 a second.
 * Each says what should come out.
 */
class GestureTrackerTest {
    private class Recording(val about: String, val expect: List<String>, val frames: List<HandFrame>)

    private fun recording(name: String): Recording {
        val text = javaClass.getResourceAsStream("/gestures/$name.json")!!.bufferedReader().readText()
        val o = Json.parseToJsonElement(text).jsonObject
        return Recording(
            about = o["about"]!!.jsonPrimitive.content,
            expect = o["expect"]!!.jsonArray.map { it.jsonPrimitive.content },
            frames = o["frames"]!!.jsonArray.map { f -> frame(f.jsonObject) },
        )
    }

    private fun frame(f: JsonObject): HandFrame {
        val marks = f["landmarks"]?.takeIf { it !is JsonNull }?.jsonArray?.map { p ->
            val xy = p as JsonArray
            xy[0].jsonPrimitive.float to xy[1].jsonPrimitive.float
        }
        return HandFrame(f["at"]!!.jsonPrimitive.long, f["category"]?.jsonPrimitive?.contentOrNull, f["score"]!!.jsonPrimitive.float, marks)
    }

    private fun play(name: String): Pair<Recording, List<String>> {
        val r = recording(name)
        val t = GestureTracker()
        return r to r.frames.mapNotNull { t.frame(it)?.wire }
    }

    private fun check(name: String) {
        val (r, got) = play(name)
        assertEquals(r.about, r.expect, got)
    }

    @Test fun an_open_palm_held_still_is_told_once() = check("open_palm_held")
    @Test fun a_sweep_to_their_right_is_a_swipe_and_not_a_palm() = check("swipe_their_right")
    @Test fun a_sweep_to_their_left_with_some_drift_is_a_swipe() = check("swipe_their_left")
    @Test fun a_hand_passing_by_is_nothing() = check("passing_hand")
    @Test fun the_same_pose_again_after_the_hand_drops_is_told_again() = check("thumb_up_twice")
    @Test fun an_unsure_guess_is_nothing() = check("unsure")
    @Test fun a_new_pose_waits_out_the_cool_down() = check("palm_then_fist")

    @Test fun a_mirrored_picture_swaps_the_swipes() {
        val r = recording("swipe_their_right")
        val t = GestureTracker(mirrored = true)
        assertEquals(listOf("swipe_left"), r.frames.mapNotNull { t.frame(it)?.wire })
    }

    @Test fun a_pause_in_the_frames_starts_afresh() {
        val r = recording("open_palm_held")
        val t = GestureTracker()
        assertEquals(Gesture.OPEN_PALM, r.frames.take(2).mapNotNull { t.frame(it) }.single())
        // The same palm, but the camera paused for three seconds: a new pose, told again.
        val later = r.frames.drop(2).take(2).map { HandFrame(it.at + 3_000, it.category, it.score, it.landmarks) }
        assertEquals(listOf(Gesture.OPEN_PALM), later.mapNotNull { t.frame(it) })
    }

    @Test fun the_categories_are_mediapipe_s() {
        assertEquals(Gesture.OPEN_PALM, Gesture.ofCategory("Open_Palm"))
        assertEquals(Gesture.I_LOVE_YOU, Gesture.ofCategory("ILoveYou"))
        assertEquals(Gesture.THUMB_DOWN, Gesture.ofCategory("Thumb_Down"))
        assertNull(Gesture.ofCategory("None"))
        assertNull(Gesture.ofCategory(null))
        assertEquals(
            listOf("open_palm", "closed_fist", "pointing_up", "thumb_up", "thumb_down", "victory", "i_love_you", "swipe_left", "swipe_right"),
            Gesture.entries.map { it.wire },
        )
    }

    @Test fun a_frame_without_all_21_landmarks_has_no_palm() {
        assertNull(HandFrame(0, "Open_Palm", 0.9f, List(5) { 0.5f to 0.5f }).palm)
        assertNull(HandFrame(0, null, 0f, null).palm)
    }
}

class GestureConfigTest {
    private fun cfg(text: String) = GestureConfig.from(Json.parseToJsonElement(text).jsonObject)

    @Test fun off_by_default_and_out_of_range_is_the_default() {
        assertEquals(GestureConfig(), cfg("{}"))
        assertFalse(GestureConfig().enabled)
        assertEquals(GestureConfig(true, 2.0), cfg("""{"enabled": true, "fps": 2}"""))
        assertEquals(GestureConfig.DEFAULT_FPS, cfg("""{"enabled": true, "fps": 60}""").fps, 0.0)
        assertEquals(250L, GestureConfig(true, 4.0).intervalMs)
    }

    @Test fun the_agent_config_carries_it() {
        val c = AgentConfig().merge(Json.parseToJsonElement("""{"gestures": {"enabled": true, "fps": 3}}""").jsonObject)
        assertEquals(GestureConfig(true, 3.0), c.gestures)
        // Absent: kept as it was.
        assertEquals(c.gestures, c.merge(Json.parseToJsonElement("{}").jsonObject).gestures)
    }

    @Test fun only_awake_in_front_allowed_cool_and_not_on_a_low_battery() {
        val on = GestureConfig(enabled = true)
        assertTrue(GesturePolicy.run(on, foreground = true, screenAwake = true, hasPermission = true, hot = false, battery = 80, plugged = false))
        assertFalse(GesturePolicy.run(GestureConfig(), true, true, true, false, 80, true))
        assertFalse(GesturePolicy.run(on, foreground = false, screenAwake = true, hasPermission = true, hot = false, battery = 80, plugged = true))
        assertFalse(GesturePolicy.run(on, foreground = true, screenAwake = false, hasPermission = true, hot = false, battery = 80, plugged = true))
        assertFalse(GesturePolicy.run(on, true, true, hasPermission = false, hot = false, battery = 80, plugged = true))
        assertFalse(GesturePolicy.run(on, true, true, true, hot = true, battery = 80, plugged = true))
        assertFalse(GesturePolicy.run(on, true, true, true, false, battery = 20, plugged = false))
        // Plugged in, or nothing known: a low reading does not stop it.
        assertTrue(GesturePolicy.run(on, true, true, true, false, battery = 20, plugged = true))
        assertTrue(GesturePolicy.run(on, true, true, true, false, battery = null, plugged = null))
    }

    @Test fun on_battery_half_the_rate() {
        assertEquals(4.0, GesturePolicy.fps(GestureConfig(true, 4.0), plugged = true), 0.0)
        assertEquals(2.0, GesturePolicy.fps(GestureConfig(true, 4.0), plugged = false), 0.0)
        assertEquals(GestureConfig.MIN_FPS, GesturePolicy.fps(GestureConfig(true, 1.0), plugged = false), 0.0)
        assertEquals(4.0, GesturePolicy.fps(GestureConfig(true, 4.0), plugged = null), 0.0)
    }
}
