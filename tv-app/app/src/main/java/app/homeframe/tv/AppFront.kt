package app.homeframe.tv

import android.app.usage.UsageEvents

/**
 * The app in front, and the ones still on screen behind it, from Android's usage events as they
 * are read (TvActivity). Kept apart from Android's own classes so the reading can be tested.
 */
class AppFront {
    var front = ""
        private set
    /** Screens that left the front without leaving the display: a picture in the corner, or under a dialog. */
    private val behind = LinkedHashMap<String, String>()
    private var readTo = 0L

    /**
     * Where to read from at [now]. A little before the last read: Android writes an event down a
     * moment after it happened, and one missed would leave the app before it in front. All over
     * again when the clock was set back (a kid in Settings): every event since would otherwise be
     * older than what was already read, and no app would ever be seen again (#364).
     */
    fun from(now: Long): Long {
        val from = if (readTo == 0L || now < readTo) now - FIRST_MS else readTo - OVERLAP_MS
        readTo = now
        return from
    }

    fun note(app: String, screen: String, type: Int) {
        val key = "$app/$screen"
        when (type) {
            UsageEvents.Event.ACTIVITY_RESUMED -> { front = app; behind -= key }
            UsageEvents.Event.ACTIVITY_PAUSED -> behind[key] = app
            UsageEvents.Event.ACTIVITY_STOPPED -> behind -= key
        }
    }

    /** The apps behind the front one still on screen. */
    fun behind(): Set<String> = behind.values.filterTo(mutableSetOf()) { it != front }

    companion object {
        const val FIRST_MS = 6 * 3600_000L
        const val OVERLAP_MS = 10_000L
    }
}
