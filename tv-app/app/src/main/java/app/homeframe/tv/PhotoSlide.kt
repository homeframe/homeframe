package app.homeframe.tv

import android.content.Context
import android.graphics.Bitmap
import android.graphics.drawable.Drawable
import android.util.TypedValue
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout

/** A photo as the slideshow draws it: [fill] is its blurred copy, when it is to be shown whole over one. */
class SlidePhoto(val photo: Drawable, val fill: Bitmap? = null)

/**
 * One picture of the slideshow (Slideshow.kt), or two portraits side by side with a thin seam
 * between. The whole of it fades and slides as one.
 */
class PhotoSlide(ctx: Context) : LinearLayout(ctx) {
    private class Pane(ctx: Context) : FrameLayout(ctx) {
        val fill = ImageView(ctx).apply { scaleType = ImageView.ScaleType.CENTER_CROP }
        val photo = ImageView(ctx).apply { scaleType = ImageView.ScaleType.CENTER_CROP }
        init {
            addView(fill, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
            addView(photo, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT))
        }

        fun show(p: SlidePhoto?, whole: Boolean) {
            fill.setImageBitmap(p?.fill)
            fill.visibility = if (p?.fill != null) VISIBLE else GONE
            photo.scaleType = if (whole || p?.fill != null) ImageView.ScaleType.FIT_CENTER else ImageView.ScaleType.CENTER_CROP
            photo.setImageDrawable(p?.photo)
        }
    }

    private val first = Pane(ctx)
    private val second = Pane(ctx)

    init {
        orientation = HORIZONTAL
        val seam = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, SEAM_DP, resources.displayMetrics).toInt()
        addView(first, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f))
        addView(second, LayoutParams(0, LayoutParams.MATCH_PARENT, 1f).apply { marginStart = seam })
        second.visibility = GONE
    }

    /** [whole]: a child's drawing, shown to its edges on black, never cropped. */
    fun show(photo: SlidePhoto, beside: SlidePhoto? = null, whole: Boolean = false) {
        first.show(photo, whole)
        second.show(beside, false)
        second.visibility = if (beside != null) VISIBLE else GONE
    }

    /** Only a photo over its own fill has anything under it: every other fade needs no layer of its own. */
    override fun hasOverlappingRendering() = first.fill.visibility == VISIBLE || second.fill.visibility == VISIBLE

    private companion object { const val SEAM_DP = 3f }
}
