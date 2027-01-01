package app.homeframe.tv

import kotlin.math.roundToInt

/**
 * Room controls over any app (#398), the parts with no screen: when the remote's key opens them,
 * and what the panel lists. Everything here comes from what the TV already has: its config (the
 * room's lights, its one-press scene buttons, its speaker, its thermostat), its access (a Kid or
 * Guest TV is offered only what its profile may switch) and the states it already watches
 * (subscribedEntities): opening the panel asks the server for nothing.
 */
object RoomControlsLogic {
    enum class Kind { ALL_LIGHTS, LIGHT, SCENE, VOLUME, CLIMATE }

    /** One row of the panel, top to bottom: the D-pad's Up and Down walk them in this order. */
    data class Row(val kind: Kind, val id: String = "", val label: String = "")

    const val MAX_LIGHTS = 8
    const val MAX_SCENES = 6
    /** A volume step, in percent: twenty presses from silent to full. */
    const val VOLUME_STEP = 5

    /**
     * Whether this key opens (or closes) the panel: only once the admin turned it on, only for its
     * key, and only where the TV may draw over other apps. Otherwise the key is left alone for the
     * app in front, as if Homeframe were not there.
     */
    fun opens(rc: RoomControlsConfig, keyName: String, overlay: Boolean): Boolean =
        rc.enabled && overlay && rc.key.isNotBlank() && keyName == rc.key

    /**
     * The panel's rows: the room's lights (all of them, then each), its scene buttons, its
     * speaker's volume and its thermostat, each only when the TV has it and may switch it.
     * [lights] is roomLights(), already filtered by the profile.
     */
    fun rows(cfg: TvConfig, access: MusicAccess, states: Map<String, EntityState>, lights: List<String>): List<Row> {
        val out = mutableListOf<Row>()
        val known = lights.distinct().filter { it in states }.take(MAX_LIGHTS)
        if (known.isNotEmpty()) {
            out += Row(Kind.ALL_LIGHTS)
            known.forEach { out += Row(Kind.LIGHT, it) }
        }
        // the one-press buttons that run a scene (tv/actions.py "scene:"); the server left out
        // any this TV's profile may not run (tv/access.py)
        cfg.quick_actions.filter { it.action.startsWith("scene:") && it.action.length > 6 }
            .distinctBy { it.action }.take(MAX_SCENES)
            .forEach { out += Row(Kind.SCENE, it.action, it.label) }
        val speaker = cfg.music_player
        if (speaker.isNotBlank() && access.full && access.maySwitch(speaker) && states[speaker]?.let(::volume) != null)
            out += Row(Kind.VOLUME, speaker)
        val climate = cfg.climate_entity
        if (climate.isNotBlank() && access.maySwitch(climate) && states[climate]?.let(::target) != null)
            out += Row(Kind.CLIMATE, climate)
        return out
    }

    /** The speaker's volume, 0..1, or null when it says none (off, unavailable). */
    fun volume(s: EntityState): Double? =
        if (s.state == "unavailable" || s.state == "off") null else (s.attrs["volume_level"] as? Number)?.toDouble()

    /** [percent] moved [step] steps (+1 louder, -1 quieter), kept within 0..100. */
    fun stepVolume(percent: Int, step: Int): Int = (percent + step * VOLUME_STEP).coerceIn(0, 100)

    fun percent(level: Double): Int = (level * 100).roundToInt().coerceIn(0, 100)

    /** A thermostat's set point: one temperature, or a low and a high (heat_cool). */
    data class Target(val single: Double? = null, val low: Double? = null, val high: Double? = null) {
        fun moved(by: Double, min: Double, max: Double): Target =
            if (single != null) Target(single = (single + by).coerceIn(min, max))
            else Target(low = ((low ?: 0.0) + by).coerceIn(min, max), high = ((high ?: 0.0) + by).coerceIn(min, max))
    }

    /** What it is set to, or null for one that is off, unavailable or says no set point. */
    fun target(s: EntityState): Target? {
        if (s.state == "unavailable" || s.state == "off") return null
        (s.attrs["temperature"] as? Number)?.let { return Target(single = it.toDouble()) }
        val low = (s.attrs["target_temp_low"] as? Number)?.toDouble()
        val high = (s.attrs["target_temp_high"] as? Number)?.toDouble()
        return if (low != null && high != null) Target(low = low, high = high) else null
    }

    /** Home Assistant's own step for it (target_temp_step), else a whole degree. */
    fun tempStep(s: EntityState): Double =
        (s.attrs["target_temp_step"] as? Number)?.toDouble()?.takeIf { it > 0 && it <= 5 } ?: 1.0

    /** The set point [steps] steps warmer (negative: cooler), within the thermostat's own limits. */
    fun stepTemp(s: EntityState, from: Target, steps: Int): Target {
        val min = (s.attrs["min_temp"] as? Number)?.toDouble() ?: -100.0
        val max = (s.attrs["max_temp"] as? Number)?.toDouble() ?: 200.0
        return from.moved(steps * tempStep(s), min, max)
    }

    /** climate.set_temperature's data for [t]. */
    fun tempCall(entity: String, t: Target): Map<String, Any?> =
        if (t.single != null) mapOf("entity_id" to entity, "temperature" to t.single)
        else mapOf("entity_id" to entity, "target_temp_low" to t.low, "target_temp_high" to t.high)

    /** "70°", "20.5°", or "68–74°". */
    fun tempText(t: Target): String {
        fun d(v: Double?) = if (v == null) "–" else if (v % 1.0 == 0.0) v.toInt().toString() else "%.1f".format(java.util.Locale.US, v)
        return if (t.single != null) "${d(t.single)}°" else "${d(t.low)}–${d(t.high)}°"
    }
}
