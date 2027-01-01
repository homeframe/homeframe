package app.homeframe.tv

import app.homeframe.tv.RoomControlsLogic.Kind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Room controls over any app (#398): when the key opens them, and what they list. */
class RoomControlsTest {
    private fun st(id: String, state: String, attrs: Map<String, Any?> = emptyMap()) = id to EntityState(id, state, attrs)

    private val states = mapOf(
        st("light.lamp", "on", mapOf("brightness" to 128)),
        st("light.ceiling", "off"),
        st("media_player.living_room", "playing", mapOf("volume_level" to 0.42)),
        st("climate.main_floor", "heat", mapOf("temperature" to 70, "min_temp" to 45, "max_temp" to 90)),
    )
    private val cfg = TvConfig(
        room_lights = listOf("light.lamp", "light.ceiling"),
        quick_actions = listOf(QuickAction("Movie time", "scene:movie_time"), QuickAction("Lights", "lights_toggle"),
            QuickAction("Lock up", "lock_up"), QuickAction("Movie again", "scene:movie_time")),
        music_player = "media_player.living_room",
        climate_entity = "climate.main_floor",
    )

    @Test fun offUntilTurnedOn() {
        val json = kotlinx.serialization.json.Json { ignoreUnknownKeys = true }
        val none = json.decodeFromString(TvConfig.serializer(), "{}").room_controls
        assertFalse(none.enabled)
        assertFalse(RoomControlsLogic.opens(none, "KEYCODE_BOOKMARK", overlay = true))
        val on = json.decodeFromString(TvConfig.serializer(),
            """{"room_controls": {"enabled": true, "key": "KEYCODE_PROG_GREEN"}}""").room_controls
        assertTrue(RoomControlsLogic.opens(on, "KEYCODE_PROG_GREEN", overlay = true))
    }

    @Test fun theKeyStaysTheAppsWithoutTheOverlayOrForAnyOtherKey() {
        val rc = RoomControlsConfig(enabled = true, key = "KEYCODE_BOOKMARK")
        assertFalse(RoomControlsLogic.opens(rc, "KEYCODE_BOOKMARK", overlay = false))   // no "Display over other apps"
        for (k in listOf("KEYCODE_DPAD_CENTER", "KEYCODE_BACK", "KEYCODE_MEDIA_PLAY_PAUSE", "KEYCODE_VOLUME_UP"))
            assertFalse(k, RoomControlsLogic.opens(rc, k, overlay = true))
        assertFalse(RoomControlsLogic.opens(rc.copy(key = ""), "", overlay = true))
    }

    @Test fun oneColumnTopToBottom() {
        val rows = RoomControlsLogic.rows(cfg, MusicAccess(), states, listOf("light.lamp", "light.ceiling"))
        assertEquals(listOf(Kind.ALL_LIGHTS, Kind.LIGHT, Kind.LIGHT, Kind.SCENE, Kind.VOLUME, Kind.CLIMATE), rows.map { it.kind })
        // scenes only, each once: never a lock or another button
        assertEquals(listOf("scene:movie_time"), rows.filter { it.kind == Kind.SCENE }.map { it.id })
        assertEquals("Movie time", rows.first { it.kind == Kind.SCENE }.label)
    }

    @Test fun onlyWhatTheTvHasAndMaySwitch() {
        assertEquals(emptyList<Kind>(), RoomControlsLogic.rows(TvConfig(), MusicAccess(), states, emptyList()).map { it.kind })
        // a light the TV doesn't watch (no state) is left out, as is a guest's speaker
        val guest = MusicAccess(music = "queue", profile = "guest", blocked = listOf("climate.main_floor"))
        val rows = RoomControlsLogic.rows(cfg, guest, states, listOf("light.lamp", "light.gone"))
        assertEquals(listOf(Kind.ALL_LIGHTS, Kind.LIGHT, Kind.SCENE), rows.map { it.kind })
        // an unavailable speaker or a thermostat that is off has no level to change
        val off = states + st("media_player.living_room", "unavailable") + st("climate.main_floor", "off")
        assertTrue(RoomControlsLogic.rows(cfg, MusicAccess(), off, emptyList()).none { it.kind == Kind.VOLUME || it.kind == Kind.CLIMATE })
    }

    @Test fun volumeSteps() {
        assertEquals(42, RoomControlsLogic.percent(0.42))
        assertEquals(47, RoomControlsLogic.stepVolume(42, 1))
        assertEquals(37, RoomControlsLogic.stepVolume(42, -1))
        assertEquals(100, RoomControlsLogic.stepVolume(98, 1))
        assertEquals(0, RoomControlsLogic.stepVolume(3, -1))
    }

    @Test fun thermostatSteps() {
        val c = states.getValue("climate.main_floor")
        val t = RoomControlsLogic.target(c)!!
        assertEquals("70°", RoomControlsLogic.tempText(t))
        val warmer = RoomControlsLogic.stepTemp(c, t, 1)
        assertEquals(mapOf("entity_id" to "climate.main_floor", "temperature" to 71.0), RoomControlsLogic.tempCall(c.id, warmer))
        // its own limits and its own step
        assertEquals(90.0, RoomControlsLogic.stepTemp(c, RoomControlsLogic.Target(single = 89.5), 1).single)
        val half = EntityState("climate.c", "heat", mapOf("temperature" to 20.5, "target_temp_step" to 0.5))
        assertEquals("21°", RoomControlsLogic.tempText(RoomControlsLogic.stepTemp(half, RoomControlsLogic.target(half)!!, 1)))
        assertEquals("20.5°", RoomControlsLogic.tempText(RoomControlsLogic.target(half)!!))
        // heat_cool: both ends move
        val range = EntityState("climate.r", "heat_cool", mapOf("target_temp_low" to 68, "target_temp_high" to 74))
        val cooler = RoomControlsLogic.stepTemp(range, RoomControlsLogic.target(range)!!, -1)
        assertEquals("67–73°", RoomControlsLogic.tempText(cooler))
        assertEquals(mapOf("entity_id" to "climate.r", "target_temp_low" to 67.0, "target_temp_high" to 73.0), RoomControlsLogic.tempCall("climate.r", cooler))
        assertNull(RoomControlsLogic.target(EntityState("climate.x", "heat", emptyMap())))
    }

    @Test fun wordsInEveryLanguage() {
        for (tag in listOf("", "ar", "de", "sv", "en-GB")) {
            val w = ResWords(tag)
            assertTrue(tag, w.s(R.string.rc_subtitle).isNotBlank())
            assertTrue(tag, w.s(R.string.rc_volume, "Sonos").contains("Sonos"))
            assertTrue(tag, w.s(R.string.rc_percent, "42").contains("42"))
        }
    }
}
