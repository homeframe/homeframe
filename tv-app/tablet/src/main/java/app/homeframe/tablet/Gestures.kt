package app.homeframe.tablet

import kotlinx.serialization.json.JsonObject
import kotlin.math.abs

/**
 * Hand gestures in front of the tablet (#241, from #85: "an open hand pauses music"),
 * as the server serves them (`gestures` in the agent config): off by default; on, the
 * front camera's frames are looked at for a hand at [fps] while the screen is awake,
 * on the tablet only ([GestureSense]). What each gesture does is the server's: the
 * tablet only says which one it saw (`POST /api/agent/gesture`).
 */
data class GestureConfig(val enabled: Boolean = false, val fps: Double = DEFAULT_FPS) {
    /** Milliseconds between looked-at frames. */
    val intervalMs: Long get() = (1000.0 / fps).toLong()

    companion object {
        /** Low: a hand held up for a moment is seen in two or three frames. */
        const val DEFAULT_FPS = 4.0
        const val MIN_FPS = 1.0
        // Our own camera runs at about 5 a second (OwnFaceCamera).
        const val MAX_FPS = 5.0

        /** The served object; anything missing or out of range is the default. */
        fun from(o: JsonObject): GestureConfig = GestureConfig(
            enabled = o.bool("enabled") ?: false,
            fps = o.num("fps")?.takeIf { it.isFinite() && it in MIN_FPS..MAX_FPS } ?: DEFAULT_FPS,
        )
    }
}

/** The gestures the tablet tells: MediaPipe's canned ones and two swipes. [wire] is the server's name. */
enum class Gesture(val wire: String) {
    OPEN_PALM("open_palm"),
    CLOSED_FIST("closed_fist"),
    POINTING_UP("pointing_up"),
    THUMB_UP("thumb_up"),
    THUMB_DOWN("thumb_down"),
    VICTORY("victory"),
    I_LOVE_YOU("i_love_you"),
    /** The hand moved to the person's left, as they see it. */
    SWIPE_LEFT("swipe_left"),
    SWIPE_RIGHT("swipe_right"),
    ;

    val swipe: Boolean get() = this == SWIPE_LEFT || this == SWIPE_RIGHT

    companion object {
        /** MediaPipe Gesture Recognizer's category name (`Open_Palm`, `ILoveYou`; `None` is none). */
        fun ofCategory(name: String?): Gesture? = when (name) {
            "Open_Palm" -> OPEN_PALM
            "Closed_Fist" -> CLOSED_FIST
            "Pointing_Up" -> POINTING_UP
            "Thumb_Up" -> THUMB_UP
            "Thumb_Down" -> THUMB_DOWN
            "Victory" -> VICTORY
            "ILoveYou" -> I_LOVE_YOU
            else -> null
        }
    }
}

/**
 * One looked-at frame: the recognizer's best category and its score, and the hand's 21
 * landmarks (x, y, 0..1 of the upright picture as the front camera sees it, not
 * mirrored), or none when no hand was found.
 */
class HandFrame(val at: Long, val category: String?, val score: Float, val landmarks: List<Pair<Float, Float>>?) {
    /** The palm's middle: the wrist and the four knuckles (MediaPipe's 0, 5, 9, 13, 17). */
    val palm: Pair<Float, Float>? get() {
        val l = landmarks?.takeIf { it.size >= 21 } ?: return null
        val idx = intArrayOf(0, 5, 9, 13, 17)
        return Pair(idx.map { l[it].first }.average().toFloat(), idx.map { l[it].second }.average().toFloat())
    }
}

/**
 * Frames in, gestures out, once each: what makes a hand in the frames a gesture and not
 * noise. A pose (open palm, thumb up...) counts when the recognizer says it, sure
 * enough ([minScore]), in [holdFrames] frames in a row, with the palm held still
 * ([stillMax]): a hand passing by, or one sweeping across, is not a pose. A swipe is
 * the palm crossing at least [swipeMin] of the picture sideways within [swipeWindowMs],
 * more across than up or down. After a gesture nothing more is told for [cooldownMs],
 * and the same pose is told again only after the hand drops or changes: holding a palm
 * up pauses the music once, not every second.
 *
 * Frames come from a camera looking at the person, so moving to their left moves the
 * hand to the picture's right ([mirrored] when the picture is already flipped).
 */
class GestureTracker(
    private val holdFrames: Int = 2,
    private val minScore: Float = 0.6f,
    private val stillMax: Float = 0.08f,
    private val swipeMin: Float = 0.25f,
    private val swipeWindowMs: Long = 1_000L,
    private val cooldownMs: Long = 1_500L,
    /** A frame further than this after the last one starts afresh (the camera paused). */
    private val gapMs: Long = 1_500L,
    private val mirrored: Boolean = false,
) {
    private val track = ArrayDeque<Pair<Long, Pair<Float, Float>>>()
    private var streakOf: Gesture? = null
    private val streak = ArrayList<Pair<Float, Float>>()
    private var latched: Gesture? = null
    private var quietUntil = Long.MIN_VALUE
    private var last = Long.MIN_VALUE

    fun reset() {
        track.clear(); streak.clear(); streakOf = null; latched = null; last = Long.MIN_VALUE
    }

    fun frame(f: HandFrame): Gesture? {
        if (last != Long.MIN_VALUE && f.at - last > gapMs) { track.clear(); streak.clear(); streakOf = null; latched = null }
        last = f.at
        val palm = f.palm
        if (palm == null) {
            // No hand: the next pose is a new one.
            track.clear(); streak.clear(); streakOf = null; latched = null
            return null
        }
        track.addLast(f.at to palm)
        while (track.isNotEmpty() && f.at - track.first().first > swipeWindowMs) track.removeFirst()

        val swipe = swipe()
        if (swipe != null) {
            track.clear(); streak.clear(); streakOf = null
            return tell(swipe, f.at)
        }

        val pose = Gesture.ofCategory(f.category)?.takeIf { f.score >= minScore }
        if (pose != streakOf) { streak.clear(); streakOf = pose }
        if (pose == null) { if (latched?.swipe != true) latched = null; return null }
        streak += palm
        // After a swipe the hand drops before it makes a pose: the palm that swiped is not a pause.
        if (streak.size < holdFrames || pose == latched || latched?.swipe == true) return null
        if (spread(streak.takeLast(holdFrames)) > stillMax) return null
        return tell(pose, f.at)
    }

    /** Told unless still cooling down; a pose held through the cool-down is told when it ends. */
    private fun tell(g: Gesture, at: Long): Gesture? {
        if (at < quietUntil) return null
        quietUntil = at + cooldownMs
        latched = g
        return g
    }

    private fun swipe(): Gesture? {
        if (track.size < 2) return null
        val (x0, y0) = track.first().second
        val (x1, y1) = track.last().second
        val dx = x1 - x0
        val dy = y1 - y0
        if (abs(dx) < swipeMin || abs(dx) < 2 * abs(dy)) return null
        // Unmirrored, the picture's right is the person's left.
        val towardTheirLeft = if (mirrored) dx < 0 else dx > 0
        return if (towardTheirLeft) Gesture.SWIPE_LEFT else Gesture.SWIPE_RIGHT
    }

    private fun spread(points: List<Pair<Float, Float>>): Float {
        val xs = points.map { it.first }
        val ys = points.map { it.second }
        return maxOf(xs.max() - xs.min(), ys.max() - ys.min())
    }
}

/**
 * When gestures may look: the setting on, the kiosk in front with its screen awake (an
 * asleep or black screen has nobody to answer), the camera allowed and not too hot, and
 * on battery not below [LOW_BATTERY] percent. On battery the frame rate is halved.
 */
object GesturePolicy {
    const val LOW_BATTERY = 30

    fun run(cfg: GestureConfig, foreground: Boolean, screenAwake: Boolean, hasPermission: Boolean, hot: Boolean,
            battery: Int?, plugged: Boolean?): Boolean =
        cfg.enabled && foreground && screenAwake && hasPermission && !hot &&
            !(plugged == false && battery != null && battery < LOW_BATTERY)

    /** The rate to look at: the served one plugged in (or not known), half of it on battery. */
    fun fps(cfg: GestureConfig, plugged: Boolean?): Double =
        if (plugged == false) maxOf(GestureConfig.MIN_FPS, cfg.fps / 2) else cfg.fps
}
