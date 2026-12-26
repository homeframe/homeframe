package app.homeframe.tv

import android.content.Context

/**
 * Which picture the slideshow shows next, by the house's photo rules (#240).
 *
 * The server sends the list and how to walk it ([SaverShow], the bundle's `screensaver_show`):
 *  - nothing said: as the slideshow always went, from somewhere of its own choosing, in the
 *    list's order, round and round;
 *  - `ordered`: the order is the server's (today's memories first, newer photos sooner, the
 *    kids' drawings spread among the photos), so it starts at the top;
 *  - `no_repeats`: a picture does not come back until every one has had its turn. What was
 *    shown is kept here on the TV ([SeenPhotos]), so it holds across a restart and with the
 *    server out of reach. In the server's order the next one is the first not yet shown; with
 *    no order of the server's it is any one of them, so each round is a new shuffle.
 *
 * The drawings ([SaverShow.whole]) have a round of their own inside the photos': once each
 * has been shown and photos are still waiting, a drawing comes round again after every few
 * photos, as on a wall.
 *
 * No Android here, so it is tested as it is (PhotoRoundTest).
 */
class PhotoRound(seen: Collection<String> = emptyList(), private val pick: (Int) -> Int = { (Math.random() * it).toInt() }) {
    private val seen = LinkedHashSet(seen)
    private var at = -1
    private var sinceDrawing = 0
    /** Shown early, as the second of a pair, in a walk that remembers nothing: passed over once when its turn comes. */
    private val early = HashSet<String>()

    /** What has been shown this round, oldest first (for [SeenPhotos]). */
    val remembered: List<String> get() = seen.toList()

    /** The next picture of [refs], or null when there is none. */
    fun next(refs: List<String>, show: SaverShow = SaverShow()): String? {
        if (refs.isEmpty()) return null
        if (!show.no_repeats) {
            early.retainAll(refs.toSet())
            at = if (at < 0) (if (show.ordered) 0 else pick(refs.size).coerceIn(0, refs.size - 1)) else at + 1
            // at most once round: with every one shown early, the walk goes on from here
            repeat(refs.size) { if (early.remove(refs[at % refs.size])) at++ }
            return refs[at % refs.size]
        }
        // a picture taken out of the albums is forgotten with them
        seen.retainAll(refs.toSet())
        val drawn = show.whole.filter { it in refs }.toSet()
        var fresh = refs.filter { it !in seen }
        if (fresh.isEmpty()) {
            // every one has had its turn: the next round
            seen.clear()
            fresh = refs
        }
        // every drawing shown, photos still waiting, and a few photos since the last drawing:
        // the drawing shown longest ago comes round again
        val again = if (drawn.isNotEmpty() && sinceDrawing >= DRAWING_EVERY && fresh.none { it in drawn }) seen.firstOrNull { it in drawn } else null
        val ref = again ?: if (show.ordered) fresh.first() else fresh[pick(fresh.size).coerceIn(0, fresh.size - 1)]
        sinceDrawing = if (ref in drawn) 0 else sinceDrawing + 1
        // to the end of what was shown, so the longest ago is always first
        seen.remove(ref)
        seen.add(ref)
        return ref
    }

    /**
     * The next few photos after [ref] (what [next] just gave) that could share the screen with it:
     * still to be shown this round, no drawing among them (one is shown whole, by itself).
     * [portrait]: whether a photo is one, where that is known already; one known not to be is left out.
     */
    fun ahead(refs: List<String>, ref: String, show: SaverShow = SaverShow(), portrait: (String) -> Boolean? = { null }): List<String> {
        val drawn = show.whole.toSet()
        fun free(r: String) = r != ref && r !in drawn
        if (!show.no_repeats) {
            if (at < 0 || refs.isEmpty()) return emptyList()
            return (1 until refs.size).map { refs[(at + it) % refs.size] }.filter { free(it) && it !in early }.distinct().take(LOOKAHEAD)
                .filter { portrait(it) != false }
        }
        val fresh = refs.filter { it !in seen && free(it) }
        if (show.ordered) return fresh.take(LOOKAHEAD).filter { portrait(it) != false }
        // No order of the server's: from anywhere, so it is not always the list's first. These are not
        // the photos shown next, so each looked at is a download of its own: only a couple, and
        // those known to be portraits first.
        val open = fresh.filter { portrait(it) != false }
        if (open.isEmpty()) return open
        val from = pick(open.size).coerceIn(0, open.size - 1)
        return (open.drop(from) + open.take(from)).sortedByDescending { portrait(it) == true }.take(COUPLE)
    }

    /** [ref] was shown as the second of a pair: it has had its turn. */
    fun shownBeside(ref: String, show: SaverShow = SaverShow()) {
        if (!show.no_repeats) { early.add(ref); return }
        seen.remove(ref)
        seen.add(ref)
        sinceDrawing++
    }

    companion object {
        /** How far ahead to look for a second portrait, as the walls do (pages/frame-order.js). */
        const val LOOKAHEAD = 6
        /** How many are looked at where the order is the TV's own, a new shuffle. */
        const val COUPLE = 2
        /** A drawing comes round again after this many photos (the server spreads them the same, pictures/drawings.py). */
        const val DRAWING_EVERY = 4
    }
}

/** What this TV's slideshow has shown this round, kept across restarts for "No repeats" (#240). */
object SeenPhotos {
    private const val PREFS = "slideshow"
    private const val KEY = "seen"
    /** The most remembered (the oldest go first), as the server keeps for a wall. */
    const val MOST = 6000

    fun encode(refs: List<String>): String = refs.takeLast(MOST).joinToString("\n")
    fun decode(kept: String?): List<String> = kept.orEmpty().split('\n').filter { it.isNotBlank() }

    fun load(ctx: Context): List<String> =
        runCatching { decode(ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "")) }.getOrDefault(emptyList())

    fun save(ctx: Context, refs: List<String>) {
        runCatching { ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, encode(refs)).apply() }
    }
}

/**
 * How one picture gives way to the next (#240, from #161): the screensaver's **Transition (TVs)**
 * in the admin, the bundle's `config.screensaver.effect`. `slide`: the next comes in from the
 * side the TV reads from and pushes the last one off, once per change; anything else is a
 * cross-fade. "Fade with a slow pan" is a fade too: nothing on a TV pans or drifts by itself
 * (TV app 0.16.1). With the device's animations off a slide is a fade, as every movement is.
 *
 * No Android here, so it is tested as it is (PhotoRoundTest).
 */
object PhotoChange {
    const val FADE = "fade"
    const val SLIDE = "slide"
    const val FADE_MS = 1500L
    const val SLIDE_MS = 1100L

    fun of(effect: String?, reduced: Boolean): String = if (effect == "slide" && !reduced) SLIDE else FADE
}
