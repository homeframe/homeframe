package app.homeframe.tv

/**
 * How a photo of one shape meets a screen of another in the TV's slideshow, by the walls' own
 * limits (frontend/src/pages/frame-order.js and frame-look.js): on a wide screen two portraits
 * stand side by side, and a photo that would lose too much of its height is shown whole over a
 * soft, blurred copy of itself. Side by side each is always whole: no head or feet cut off.
 * A photo wider than the screen is cropped, as it always was.
 *
 * No Android here, so it is tested as it is (PhotoFitTest).
 */
object PhotoFit {
    /** Below this width / height a photo is a portrait worth pairing. */
    const val PORTRAIT = 0.9f
    /** At or above this the screen is wide enough for two portraits. */
    const val WIDE = 1.2f
    /** How much taller than its place a photo may be and still be cropped to fill it. */
    const val CROP_LIMIT = 1.4f
    /** The blurred copy's width: tiny, so scaling it up does most of the blurring. */
    const val FILL_WIDTH = 48

    fun aspect(width: Int, height: Int): Float? = if (width > 0 && height > 0) width.toFloat() / height else null

    /** Whether a photo of this shape looks for another to stand beside on this screen. */
    fun pairs(photo: Float?, screen: Float?): Boolean = photo != null && screen != null && screen >= WIDE && photo < PORTRAIT

    /**
     * Whether a photo is shown whole over its blurred copy in a place of this shape: the screen, or
     * half of it when [paired], where none of its height is cropped.
     */
    fun whole(photo: Float?, place: Float?, paired: Boolean = false): Boolean =
        photo != null && place != null && place / photo > (if (paired) 1f else CROP_LIMIT)

    /**
     * [pixels] (ARGB, [w] x [h]) softened and darkened a little for the blurred copy: three box
     * passes each way, which is close to a true blur. A copy; tiny pictures only.
     */
    fun soften(pixels: IntArray, w: Int, h: Int): IntArray {
        var from = pixels
        repeat(3) {
            from = pass(from, w, h, 1, 0)
            from = pass(from, w, h, 0, 1)
        }
        return IntArray(from.size) { i ->
            val p = from[i]
            fun dim(shift: Int) = ((p shr shift and 0xFF) * DIM).toInt() shl shift
            (0xFF shl 24) or dim(16) or dim(8) or dim(0)
        }
    }

    private const val RADIUS = 2
    private const val DIM = 0.7f

    private fun pass(from: IntArray, w: Int, h: Int, dx: Int, dy: Int) = IntArray(from.size) { i ->
        val x = i % w
        val y = i / w
        var r = 0; var g = 0; var b = 0
        for (k in -RADIUS..RADIUS) {
            val p = from[(y + k * dy).coerceIn(0, h - 1) * w + (x + k * dx).coerceIn(0, w - 1)]
            r += p shr 16 and 0xFF; g += p shr 8 and 0xFF; b += p and 0xFF
        }
        val n = 2 * RADIUS + 1
        (0xFF shl 24) or (r / n shl 16) or (g / n shl 8) or (b / n)
    }
}
