package app.homeframe.tv

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.compose.ui.graphics.toArgb
import coil.imageLoader
import coil.request.ImageRequest
import coil.size.Dimension
import coil.size.Precision
import coil.size.Scale
import coil.size.Size
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * The slideshow used by the screensaver (SlideshowDreamService) and by
 * "start the slideshow" (SlideshowActivity). Plain Views: DreamService has no
 * Compose lifecycle. Two [PhotoSlide]s cross-fade, or slide when the admin chose
 * Slide ([PhotoChange]); two portraits share a wide screen ([PhotoFit]); time, date
 * and weather in a corner that moves every few minutes against burn-in. Which
 * picture comes next is [PhotoRound]'s (the house's photo rules, #240). Where the TV rests on
 * a clock face instead (#312: its own pick, else its screensaver's), [ClockFaceView] covers it
 * all and no photo is loaded.
 */
class SlideshowView(ctx: Context) : FrameLayout(ctx) {
    private val a = PhotoSlide(ctx)
    private val b = PhotoSlide(ctx).apply { alpha = 0f }
    private val time = TextView(ctx)
    private val sub = TextView(ctx)
    private val box = LinearLayout(ctx).apply { orientation = LinearLayout.VERTICAL }
    /** "On this day · 2022" over Immich memories, opposite the clock. */
    private val caption = TextView(ctx)
    /** The same for a pair: each at the foot of its own half, where it covers no face (at the
     *  top, whole portraits have theirs). A clock at the bottom stands above them. */
    private val halves = List(2) { TextView(ctx) }
    private val pair = LinearLayout(ctx)
    private val handler = Handler(Looper.getMainLooper())
    private val scrim = View(ctx).apply {
        background = GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP, intArrayOf(0x99000000.toInt(), 0x00000000))
    }
    private var index = (Math.random() * 1000).toInt()
    /** Which picture comes next, by the house's photo rules (#240); what it showed is read at [start]. */
    private var round = PhotoRound()
    /** When it changes: on a beat, from [start] or by its turn in the room (#412). */
    private var beat = PhotoBeat(0)
    private var front = a
    private var corner = 0
    private val scope = MainScope()
    /** The change being got ready (its pictures loading), if any. */
    private var change: Job? = null
    /** The shape (width / height) of each photo looked at, so none is fetched again only to learn it. */
    private val shapes = HashMap<String, Float>()

    private fun dp(v: Float) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics)

    init {
        setBackgroundColor(Color.BLACK)
        addView(a, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(b, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        addView(scrim, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        val inter300 = resources.getFont(R.font.inter_300)
        time.apply { textSize = 84f; setTextColor(0xE6FFFFFF.toInt()); typeface = inter300 }
        sub.apply { textSize = 24f; setTextColor(0xA6FFFFFF.toInt()); typeface = resources.getFont(R.font.inter_400) }
        // A soft shadow under the words, as the walls' clock has: the scrim is only at the
        // bottom, and the clock moves to every corner, over a white drawing or a bright sky too.
        time.setShadowLayer(dp(14f), 0f, dp(2f), 0x8C000000.toInt())
        sub.setShadowLayer(dp(8f), 0f, dp(1f), 0xA6000000.toInt())
        box.addView(time); box.addView(sub)
        addView(box, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.BOTTOM or Gravity.START).apply {
            setMargins(dp(48f).toInt(), dp(40f).toInt(), dp(48f).toInt(), dp(40f).toInt())
        })
        for (line in halves + caption) line.apply {
            textSize = 20f; setTextColor(0xD9FFFFFF.toInt()); typeface = resources.getFont(R.font.inter_400); alpha = 0f
            background = GradientDrawable().apply { cornerRadius = dp(40f); setColor(0x66000000) }
            setPadding(dp(18f).toInt(), dp(6f).toInt(), dp(18f).toInt(), dp(6f).toInt())
        }
        addView(caption, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.TOP or Gravity.END).apply {
            setMargins(dp(48f).toInt(), dp(40f).toInt(), dp(48f).toInt(), dp(40f).toInt())
        })
        // one line each, so a long one ends in "…" rather than reach into the other half
        for (line in halves) pair.addView(FrameLayout(ctx).apply {
            line.isSingleLine = true; line.ellipsize = TextUtils.TruncateAt.END
            addView(line, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL))
        }, LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginStart = dp(24f).toInt(); marginEnd = dp(24f).toInt() })
        addView(pair, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT, Gravity.BOTTOM).apply {
            bottomMargin = dp(40f).toInt()
        })
    }

    /** Burn-in: fade the clock out, move it to the next corner, fade it back in. It never drifts:
     *  content changes, nothing visibly nudges (2026-11-26). */
    private fun moveClock() {
        box.animate().alpha(0f).setDuration(1200).withEndAction {
            corner = (corner + 1) % 4
            val v = if (corner < 2) Gravity.BOTTOM else Gravity.TOP
            val h = if (corner % 2 == 0) Gravity.START else Gravity.END
            (box.layoutParams as LayoutParams).gravity = v or h
            box.gravity = h
            (caption.layoutParams as LayoutParams).gravity = (if (v == Gravity.TOP) Gravity.BOTTOM else Gravity.TOP) or
                (if (h == Gravity.START) Gravity.END else Gravity.START)
            box.translationX = 0f; box.translationY = 0f
            box.requestLayout(); caption.requestLayout()
            box.animate().alpha(1f).setDuration(1500).start()
        }.start()
    }

    /** While photos that may pair have captions, a clock at the bottom leaves room under it for a
     *  pair's: always, rather than shift as pairs come and go. */
    private fun placeClock() {
        val bundle = Repo.bundle.value
        val room = bundle.screensaver.any { it !in bundle.screensaver_show.whole && captionOf(it) != null }
        val line = halves[0].lineHeight + halves[0].paddingTop + halves[0].paddingBottom
        val under = dp(40f).toInt() + if (room) line + dp(8f).toInt() else 0
        val at = box.layoutParams as LayoutParams
        if (at.bottomMargin != under) { at.bottomMargin = under; box.requestLayout() }
    }

    private val tick = object : Runnable {
        override fun run() {
            // the TV's language and clock (Dates.kt), not US English's (#95)
            val now = java.time.LocalDateTime.now()
            time.text = Fmt.clock(now)
            val w = Repo.weather.value
            val cfg = Repo.bundle.value.config.screensaver
            sub.text = buildString {
                append(Fmt.dayDate(now))
                if (cfg.show_weather && w?.temp != null) append("  ·  ${w.temp.toInt()}° ${Weathers.label(w.condition)}")
            }
            handler.postDelayed(this, 15_000)
        }
    }

    private val next: Runnable = object : Runnable {
        override fun run() {
            val refs = Repo.bundle.value.screensaver
            val cfg = Repo.bundle.value.config.screensaver
            val interval = cfg.interval_seconds.coerceAtLeast(5) * 1000L
            placeClock()
            if (cfg.effect == "clock") {
                a.alpha = 0f; b.alpha = 0f
            } else if (refs.isNotEmpty()) {
                val show = Repo.bundle.value.screensaver_show
                val ref = round.next(refs, show) ?: refs[0]
                index++
                if (show.no_repeats) SeenPhotos.save(context, round.remembered)
                // The next one is on the beat (#412), however long this one took to load; this one
                // is up for half an interval at least.
                change = scope.launch {
                    withTimeoutOrNull(PATIENCE_MS) { change(ref, refs, show, interval / 2) }
                    handler.postDelayed(next, dwell(interval))
                }
            }
            // Burn-in: move the clock to another corner every 5 minutes.
            if (index % (300 / cfg.interval_seconds.coerceAtLeast(5)).coerceAtLeast(1) == 0) moveClock()
            if (change?.isActive != true) handler.postDelayed(this, dwell(interval))
        }
    }

    private fun dwell(interval: Long) =
        beat.wait(SystemClock.elapsedRealtime(), PhotoClock.serverMs(), interval, Repo.bundle.value.screensaver_show)

    /** Get [ref] ready, with a second portrait beside it when there is one, and change to it. One
     *  that will not load leaves the photo already up. The second is given [look] ms at most. */
    private suspend fun change(ref: String, refs: List<String>, show: SaverShow, look: Long) {
        // a child's drawing is shown to its edges, never cropped to the glass
        if (ref in show.whole) {
            swap(SlidePhoto(full(ref, null, false) ?: return), null, true, captionOf(ref))
            return
        }
        val metrics = resources.displayMetrics
        val w = if (width > 0) width else metrics.widthPixels
        val h = if (height > 0) height else metrics.heightPixels
        val screen = PhotoFit.aspect(w, h)
        val small = small(ref) ?: return
        val caption = captionOf(ref)
        if (!PhotoFit.pairs(PhotoFit.aspect(small.width, small.height), screen)) {
            swap(place(ref, small, w, h) ?: return, null, false, caption)
            return
        }
        // Whole, a portrait is as tall as the screen alone or in half of it, so it loads the
        // same either way, while the one to go beside it is looked for.
        coroutineScope {
            val one = async { place(ref, small, w / 2, h, paired = true) }
            val two = async { withTimeoutOrNull(look) { partner(ref, refs, show, screen, w / 2, h) } }
            val first = one.await()
            if (first == null) { two.cancel(); return@coroutineScope }
            val beside = two.await()
            if (beside != null) {
                round.shownBeside(beside.first, show)
                if (show.no_repeats) SeenPhotos.save(context, round.remembered)
            }
            swap(first, beside?.second, false, caption, beside?.let { captionOf(it.first) })
        }
    }

    /** The portrait to go beside [ref], loaded for its half, or null when none of the photos looked at is one. */
    private suspend fun partner(ref: String, refs: List<String>, show: SaverShow, screen: Float?, w: Int, h: Int): Pair<String, SlidePhoto>? {
        for (r in round.ahead(refs, ref, show) { shapes[it]?.let { shape -> PhotoFit.pairs(shape, screen) } }) {
            val small = small(r) ?: continue
            if (!PhotoFit.pairs(PhotoFit.aspect(small.width, small.height), screen)) continue
            return place(r, small, w, h, paired = true)?.let { r to it }
        }
        return null
    }

    /** [ref] for a place of [w] x [h]: cropped to fill it, or whole over its blurred copy (PhotoFit). */
    private suspend fun place(ref: String, small: Bitmap, w: Int, h: Int, paired: Boolean = false): SlidePhoto? = coroutineScope {
        val whole = PhotoFit.whole(PhotoFit.aspect(small.width, small.height), PhotoFit.aspect(w, h), paired)
        val fill = async(Dispatchers.Default) {
            if (!whole) return@async null
            val px = IntArray(small.width * small.height)
            small.getPixels(px, 0, small.width, 0, 0, small.width, small.height)
            Bitmap.createBitmap(PhotoFit.soften(px, small.width, small.height), small.width, small.height, Bitmap.Config.ARGB_8888)
        }
        full(ref, Size(w, h), !whole)?.let { SlidePhoto(it, fill.await()) }
    }

    private suspend fun full(ref: String, size: Size?, crop: Boolean): Drawable? =
        context.imageLoader.execute(ImageRequest.Builder(context).data(imageUrl(ref)).apply {
            if (size != null) size(size).scale(if (crop) Scale.FILL else Scale.FIT).precision(Precision.INEXACT)
        }.build()).drawable

    /** A tiny copy of [ref], for its shape and its blurred fill. The hub's file is fetched once: it
     *  says it may be kept, so [full] reads it from Coil's disk cache. */
    private suspend fun small(ref: String): Bitmap? =
        (context.imageLoader.execute(ImageRequest.Builder(context).data(imageUrl(ref))
            .size(Dimension(PhotoFit.FILL_WIDTH), Dimension.Undefined).allowHardware(false).build()).drawable as? BitmapDrawable)?.bitmap
            ?.also { b -> PhotoFit.aspect(b.width, b.height)?.let { shapes[ref] = it } }

    /** The caption in this TV's language where the hub sent what it says (#240), else its English line. */
    private fun captionOf(ref: String): String? {
        val bundle = Repo.bundle.value
        return bundle.screensaver_caption_parts[ref]?.let { Captions.text(it, captionWords(context), Fmt.locale()) }
            ?: bundle.screensaver_captions[ref]
    }

    /** [cap] and [cap2]: the captions of [one] and of [two]. */
    private fun swap(one: SlidePhoto, two: SlidePhoto?, whole: Boolean, cap: String?, cap2: String? = null) {
        val back = if (front === a) b else a
        val leaving = front
        back.animate().cancel(); leaving.animate().cancel()
        back.show(one, two, whole)
        // the admin's transition (PhotoChange, #240): a slide, or a cross-fade.
        // "crossfade_pan" is a plain cross-fade: photos never pan or zoom
        if (PhotoChange.of(Repo.bundle.value.config.screensaver.effect, ReduceMotion.on) == PhotoChange.SLIDE && width > 0) {
            // in from the side the TV reads from, pushing the last one off
            val w = width.toFloat() * (if (layoutDirection == View.LAYOUT_DIRECTION_RTL) -1 else 1)
            val ease = DecelerateInterpolator(1.5f)
            back.alpha = 1f; back.translationX = w
            back.animate().translationX(0f).setInterpolator(ease).setDuration(PhotoChange.SLIDE_MS).withLayer().start()
            leaving.animate().translationX(-w).setInterpolator(ease).setDuration(PhotoChange.SLIDE_MS).withLayer()
                .withEndAction { leaving.alpha = 0f; leaving.translationX = 0f }.start()
        } else {
            back.translationX = 0f; leaving.translationX = 0f
            // drawn once into a layer for the fade, not again for every frame of it
            back.animate().alpha(1f).setDuration(PhotoChange.FADE_MS).withLayer().start()
            leaving.animate().alpha(0f).setDuration(PhotoChange.FADE_MS).withLayer().start()
        }
        front = back
        say(caption, cap.takeIf { two == null })
        say(halves[0], cap.takeIf { two != null }); say(halves[1], cap2)
    }

    private fun say(line: TextView, text: String?) {
        if (text != null) { line.text = text; line.animate().alpha(1f).setDuration(1200).start() }
        else line.animate().alpha(0f).setDuration(800).start()
    }

    /**
     * The theme's resting stage (Looks.kt): its faces for the clock (the display face at the
     * figure weight) and the lines; and with no photo under them (the "clock" effect, or no
     * pictures), the theme's resting ground and ink on a theme of its own ground. Over photos
     * the ink stays white on the scrim. No theme: exactly as before.
     */
    private fun wearTheme() {
        val world = Repo.bundle.value.world ?: return
        if (world.stages.isEmpty()) return
        fun face(id: String, w: Int) = Faces.res(id, w)?.let { runCatching { resources.getFont(it) }.getOrNull() }
        face(world.fonts.display.ifEmpty { world.fonts.body }, world.fonts.display_weight)?.let { time.typeface = it }
        face(world.fonts.body, 400)?.let { sub.typeface = it; for (line in halves + caption) line.typeface = it }
        val noPhoto = Repo.bundle.value.config.screensaver.effect == "clock" || Repo.bundle.value.screensaver.isEmpty()
        val rest = world.stages["resting"] ?: return
        if (world.window != "theme" || !noPhoto || (world.axes["rest_face"] ?: "clock") == "photo") return
        val ground = ThemeColor.parse(rest.bg) ?: return
        val ink = ThemeColor.parse(rest.ink) ?: return
        val dim = ThemeColor.parse(rest.dim) ?: ink.copy(alpha = .7f)
        setBackgroundColor(ground.toArgb())
        scrim.visibility = View.GONE
        time.setTextColor(ink.toArgb()); sub.setTextColor(dim.toArgb())
        // no photo under the words: the theme's own ground, and no shadow under its ink
        time.setShadowLayer(0f, 0f, 0f, 0); sub.setShadowLayer(0f, 0f, 0f, 0)
    }

    /** A clock face over everything instead of the photos (#312), while the TV rests on one. */
    private var clockFace: ClockFaceView? = null

    fun start() {
        val bundle = Repo.bundle.value
        val face = ClockFaces.pick(bundle.config.clock_face, bundle.config.screensaver.clock_face, Fmt.locale().language)
        if (face != null) {
            val view = clockFace?.takeIf { it.tag == face } ?: ClockFaceView(context, face, bundle.config.screensaver.time_zone).also { v ->
                clockFace?.let { removeView(it) }
                v.tag = face
                addView(v, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
                clockFace = v
            }
            view.start()
            return
        }
        clockFace?.let { it.stop(); removeView(it) }
        clockFace = null
        runCatching { wearTheme() }
        round = PhotoRound(if (Repo.bundle.value.screensaver_show.no_repeats) SeenPhotos.load(context) else emptyList())
        beat = PhotoBeat(SystemClock.elapsedRealtime())
        handler.post(tick); handler.post(next)
    }
    fun stop() { handler.removeCallbacksAndMessages(null); change?.cancel(); clockFace?.stop() }

    override fun onDetachedFromWindow() {
        super.onDetachedFromWindow()
        stop()
        scope.cancel()
    }

    private companion object {
        /** How long a photo is given to load before the next is tried. */
        const val PATIENCE_MS = 30_000L
    }
}

/** The words a slideshow caption is said in (Captions.kt), in the app's language. */
fun captionWords(ctx: android.content.Context): Captions.Words {
    val r = ctx.resources
    return Captions.Words(
        thisDay = r.getString(R.string.caption_this_day), near = r.getString(R.string.caption_near),
        lastYear = r.getString(R.string.caption_last_year),
        yearsAgo = { n -> r.getQuantityString(R.plurals.caption_years_ago, n, Captions.number(n, Fmt.locale())) },
        week = r.getString(R.string.caption_week), birthday = r.getString(R.string.caption_birthday),
        drawing = r.getString(R.string.caption_drawing),
    )
}
