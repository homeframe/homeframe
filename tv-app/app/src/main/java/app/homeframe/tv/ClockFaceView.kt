package app.homeframe.tv

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.os.Handler
import android.os.Looper
import android.view.View
import androidx.compose.ui.graphics.toArgb
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

/**
 * A clock face full screen, for the screensaver (#312; the faces: [ClockFaces]). A plain View,
 * as the slideshow is (DreamService has no Compose lifecycle), drawn on its canvas: it redraws
 * once a minute, on the minute, and not between. Against burn-in the whole face wanders a
 * little each minute ([ClockFaces.drift]). The flip clock's changed cards turn down in a third
 * of a second; with the device's animations off they change without turning.
 *
 * Colors: the theme's resting ground and ink where the TV wears a theme, else white on black;
 * the night face is always dim warm ink on black.
 */
class ClockFaceView(ctx: Context, private val face: String, private val zoneName: String) : View(ctx) {
    private val handler = Handler(Looper.getMainLooper())
    private val light: Typeface = runCatching { resources.getFont(R.font.inter_300) }.getOrDefault(Typeface.DEFAULT)
    private val regular: Typeface = runCatching { resources.getFont(R.font.inter_400) }.getOrDefault(Typeface.DEFAULT)
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER }
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private var ground = 0xFF000000.toInt()
    private var ink = 0xE6FFFFFF.toInt()
    private var dim = 0x99FFFFFF.toInt()
    private var now: ZonedDateTime = ZonedDateTime.now(ClockFaces.zone(zoneName))
    private var shownDigits = ""
    private var turning: Set<Int> = emptySet()
    private var turn = 1f
    private var animator: ValueAnimator? = null

    init {
        if (face == "night") {
            ground = 0xFF050302.toInt(); ink = 0x99D9A066.toInt(); dim = ink
        } else runCatching { theme() }
        setBackgroundColor(ground)
    }

    /** The theme's resting stage, as the slideshow's clock wears it with no photo under it. */
    private fun theme() {
        val rest = Repo.bundle.value.world?.stages?.get("resting") ?: return
        ThemeColor.parse(rest.bg)?.let { ground = it.toArgb() }
        ThemeColor.parse(rest.ink)?.let { ink = it.toArgb(); dim = it.copy(alpha = .7f).toArgb() }
        ThemeColor.parse(rest.dim)?.let { dim = it.toArgb() }
    }

    private val tick = object : Runnable {
        override fun run() {
            now = ZonedDateTime.now(ClockFaces.zone(zoneName))
            val digits = Fmt.clock(now)
            turning = if (face == "flip" && !ReduceMotion.on) ClockFaces.turned(shownDigits, digits) else emptySet()
            shownDigits = digits
            if (turning.isNotEmpty()) {
                animator?.cancel()
                animator = ValueAnimator.ofFloat(0f, 1f).setDuration(320).apply {
                    addUpdateListener { turn = it.animatedValue as Float; invalidate() }
                    start()
                }
            } else { turn = 1f; invalidate() }
            // the next minute, on the minute
            val ms = System.currentTimeMillis()
            handler.postDelayed(this, 60_000L - ms % 60_000L + 50L)
        }
    }

    fun start() { handler.removeCallbacks(tick); handler.post(tick) }
    fun stop() { handler.removeCallbacksAndMessages(null); animator?.cancel() }

    private fun period(): String = if (Fmt.units().hour12) runCatching {
        DateTimeFormatter.ofPattern("a", Fmt.locale()).format(now)
    }.getOrDefault("") else ""

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat(); val h = height.toFloat()
        if (w <= 0f || h <= 0f) return
        val minutes = now.toEpochSecond() / 60
        val (dx, dy) = ClockFaces.drift(minutes)
        canvas.save()
        canvas.translate(dx * w, dy * h)
        val cx = w / 2; val cy = h / 2
        when (face) {
            "analog" -> analog(canvas, cx, cy, h)
            "word" -> word(canvas, cx, cy, w, h)
            "flip" -> flip(canvas, cx, cy, w, h)
            "night" -> digits(canvas, cx, cy + h * .08f, h * .30f, w, date = false)
            "big" -> digits(canvas, cx, cy + h * .06f, h * .36f, w, date = true)
            else -> digits(canvas, cx, cy, h * .22f, w, date = true)
        }
        canvas.restore()
    }

    /** The time ([size] tall at its baseline [y]), its am/pm small beside it, the date under. */
    private fun digits(canvas: Canvas, cx: Float, y: Float, size: Float, w: Float, date: Boolean) {
        val t = Fmt.clock(now)
        val p = period()
        text.typeface = light; text.color = ink; text.textSize = size
        // never wider than the screen, with a margin
        val tw = text.measureText(t)
        if (tw > w * .86f) text.textSize = size * w * .86f / tw
        val shown = text.measureText(t)
        val small = text.textSize * .22f
        val periodW = if (p.isEmpty()) 0f else small * .4f + Paint().apply { typeface = regular; textSize = small }.measureText(p)
        val x = cx - periodW / 2
        canvas.drawText(t, x, y, text)
        if (p.isNotEmpty()) {
            text.typeface = regular; text.textSize = small; text.color = dim; text.textAlign = Paint.Align.LEFT
            canvas.drawText(p, x + shown / 2 + small * .4f, y, text)
            text.textAlign = Paint.Align.CENTER
        }
        if (date) dateLine(canvas, cx, y + size * .42f, size * .14f)
    }

    private fun dateLine(canvas: Canvas, cx: Float, y: Float, size: Float) {
        text.typeface = regular; text.color = dim; text.textSize = size.coerceIn(18f, 64f)
        canvas.drawText(Fmt.dayDate(now), cx, y, text)
    }

    private fun analog(canvas: Canvas, cx: Float, cy0: Float, h: Float) {
        val r = h * .33f
        val cy = cy0 - h * .05f
        line.color = dim; line.strokeWidth = r * .02f
        canvas.drawCircle(cx, cy, r, line)
        for (mark in 0 until 12) {
            val major = mark % 3 == 0
            canvas.save(); canvas.rotate(mark * 30f, cx, cy)
            line.color = if (major) ink else dim; line.strokeWidth = r * (if (major) .035f else .02f)
            canvas.drawLine(cx, cy - r * (if (major) .86f else .82f), cx, cy - r * .72f, line)
            canvas.restore()
        }
        val (hourA, minuteA) = ClockFaces.handAngles(now.hour, now.minute)
        line.color = ink
        canvas.save(); canvas.rotate(hourA, cx, cy); line.strokeWidth = r * .07f
        canvas.drawLine(cx, cy + r * .12f, cx, cy - r * .5f, line); canvas.restore()
        canvas.save(); canvas.rotate(minuteA, cx, cy); line.strokeWidth = r * .045f
        canvas.drawLine(cx, cy + r * .16f, cx, cy - r * .78f, line); canvas.restore()
        fill.color = ink; canvas.drawCircle(cx, cy, r * .06f, fill)
        dateLine(canvas, cx, cy + r + h * .1f, h * .045f)
    }

    private fun word(canvas: Canvas, cx: Float, cy: Float, w: Float, h: Float) {
        val said = ClockFaces.inWords(now.hour, now.minute)
        text.typeface = regular; text.color = dim; text.textSize = h * .05f
        canvas.drawText(said.lead, cx, cy - h * .16f, text)
        text.typeface = light; text.color = ink; text.textSize = h * .12f
        val lines = if (text.measureText(said.words) > w * .86f) splitInTwo(said.words) else listOf(said.words)
        lines.forEachIndexed { i, l ->
            val size = text.textSize
            val tw = text.measureText(l)
            if (tw > w * .9f) text.textSize = size * w * .9f / tw
            canvas.drawText(l, cx, cy + i * h * .13f - (lines.size - 1) * h * .04f, text)
            text.textSize = size
        }
        if (said.period.isNotEmpty()) {
            text.typeface = regular; text.color = dim; text.textSize = h * .05f
            canvas.drawText(said.period, cx, cy + lines.size * h * .13f - (lines.size - 1) * h * .04f, text)
        }
    }

    private fun splitInTwo(s: String): List<String> {
        val words = s.split(' ')
        if (words.size < 2) return listOf(s)
        val half = s.length / 2
        var best = 1
        for (i in 1 until words.size) if (kotlin.math.abs(words.take(i).joinToString(" ").length - half) <
            kotlin.math.abs(words.take(best).joinToString(" ").length - half)) best = i
        return listOf(words.take(best).joinToString(" "), words.drop(best).joinToString(" "))
    }

    private fun flip(canvas: Canvas, cx: Float, cy: Float, w: Float, h: Float) {
        val t = shownDigits.ifEmpty { Fmt.clock(now) }
        val cardH = h * .42f
        val cardW = cardH * .68f
        val gap = cardW * .1f
        val sepW = cardW * .32f
        val total = t.sumOf { (if (it.isDigit()) cardW else sepW).toDouble() }.toFloat() + gap * (t.length - 1)
        val scale = if (total > w * .9f) w * .9f / total else 1f
        canvas.save(); canvas.scale(scale, scale, cx, cy)
        var x = cx - total / 2
        val top = cy - cardH / 2
        val cardColor = blend(ground, ink, .1f)
        text.typeface = light; text.textSize = cardH * .78f
        val radius = cardW * .1f
        t.forEachIndexed { i, ch ->
            if (ch.isDigit()) {
                val folding = i in turning && turn < 1f
                // the card falls from folded (flat to the eye) to open: drawn squashed toward its hinge
                val sy = if (folding) (0.15f + .85f * turn) else 1f
                canvas.save(); canvas.scale(1f, sy, x + cardW / 2, cy)
                fill.color = cardColor
                canvas.drawRoundRect(RectF(x, top, x + cardW, top + cardH), radius, radius, fill)
                text.color = ink
                val fm = text.fontMetrics
                canvas.drawText(ch.toString(), x + cardW / 2, cy - (fm.ascent + fm.descent) / 2, text)
                canvas.restore()
                // the hinge across the middle
                line.color = ground; line.strokeWidth = cardH * .012f
                canvas.drawLine(x, cy, x + cardW, cy, line)
                x += cardW + gap
            } else {
                text.color = dim
                val fm = text.fontMetrics
                canvas.drawText(ch.toString(), x + sepW / 2, cy - (fm.ascent + fm.descent) / 2, text)
                x += sepW + gap
            }
        }
        canvas.restore()
        val p = period()
        if (p.isNotEmpty()) { text.typeface = regular; text.color = dim; text.textSize = h * .045f
            canvas.drawText(p, cx, cy + cardH * scale / 2 + h * .08f, text) }
    }

    private fun blend(a: Int, b: Int, k: Float): Int {
        fun ch(x: Int, s: Int) = (x shr s) and 0xFF
        fun mix(s: Int) = (ch(a, s) + (ch(b, s) - ch(a, s)) * k).toInt().coerceIn(0, 255)
        return (0xFF shl 24) or (mix(16) shl 16) or (mix(8) shl 8) or mix(0)
    }
}
