package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** How a photo meets the TV's screen (PhotoFit.kt): two portraits side by side, one whole, or cropped. */
class PhotoFitTest {
    private val tv = 16f / 9
    private val half = 8f / 9

    @Test fun portraitsPairOnAWideScreenOnly() {
        assertTrue(PhotoFit.pairs(3f / 4, tv))
        assertTrue(PhotoFit.pairs(9f / 16, tv))
        assertFalse(PhotoFit.pairs(4f / 3, tv))
        assertFalse(PhotoFit.pairs(1f, tv))
        assertFalse("a TV hung upright", PhotoFit.pairs(3f / 4, 9f / 16))
        assertFalse("a shape not known", PhotoFit.pairs(null, tv))
    }

    @Test fun aPhotoThatWouldLoseTooMuchOfItsHeightIsShownWhole() {
        assertTrue("a portrait alone", PhotoFit.whole(3f / 4, tv))
        assertTrue("a square", PhotoFit.whole(1f, tv))
        assertFalse(PhotoFit.whole(4f / 3, tv))
        assertFalse(PhotoFit.whole(3f / 2, tv))
        assertFalse("a panorama is cropped at its sides, as before", PhotoFit.whole(3f, tv))
        assertFalse(PhotoFit.whole(null, tv))
    }

    @Test fun sideBySideEachPortraitIsWhole() {
        for (portrait in listOf(9f / 16, 2f / 3, 3f / 4, 4f / 5)) assertTrue("$portrait", PhotoFit.whole(portrait, half, paired = true))
    }

    @Test fun aShapeNeedsBothSides() {
        assertEquals(0.75f, PhotoFit.aspect(48, 64)!!, 0f)
        assertNull(PhotoFit.aspect(0, 64))
    }

    @Test fun theBlurredCopyIsSofterDarkerAndOpaque() {
        // a black picture with one white column
        val w = 9; val h = 5
        val px = IntArray(w * h) { if (it % w == 4) -1 else 0xFF000000.toInt() }
        val out = PhotoFit.soften(px, w, h)
        fun red(x: Int) = out[2 * w + x] shr 16 and 0xFF
        assertTrue(out.all { it ushr 24 == 0xFF })
        assertTrue("spread to its neighbors", red(2) > 0)
        assertTrue(red(4) in red(3)..178)
        assertEquals("the same either side", red(3), red(5))
        // an even color stays even, only darker
        assertTrue(PhotoFit.soften(IntArray(w * h) { -1 }, w, h).all { it shr 16 and 0xFF == 178 })
    }
}
