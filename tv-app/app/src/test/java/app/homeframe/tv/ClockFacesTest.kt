package app.homeframe.tv

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/** The TV screensaver's clock faces (#312), as the walls' (#308, frontend clock-faces tests). */
class ClockFacesTest {
    @Test fun `the tv's own pick wins over its screensaver's`() {
        assertEquals("flip", ClockFaces.pick("flip", "analog", "en"))
        assertEquals("analog", ClockFaces.pick("", "analog", "en"))
        assertNull(ClockFaces.pick("photos", "analog", "en"))
        assertNull(ClockFaces.pick("", "", "en"))
        assertNull(ClockFaces.pick("sundial", "", "en"))
    }

    @Test fun `the word clock is english, another language gets big time`() {
        assertEquals("word", ClockFaces.pick("word", "", "en"))
        assertEquals("big", ClockFaces.pick("word", "", "ar"))
        assertEquals("big", ClockFaces.pick("", "word", "ja"))
    }

    @Test fun `the time in words to the nearest five minutes`() {
        assertEquals(ClockFaces.Words("It’s", "quarter past eight", "in the evening"), ClockFaces.inWords(20, 14))
        assertEquals(ClockFaces.Words("It’s", "quarter past ten", "at night"), ClockFaces.inWords(22, 14))
        assertEquals(ClockFaces.Words("It’s", "quarter to twelve", "in the morning"), ClockFaces.inWords(11, 45))
        assertEquals(ClockFaces.Words("It’s", "noon", ""), ClockFaces.inWords(11, 58))
        assertEquals(ClockFaces.Words("It’s", "midnight", ""), ClockFaces.inWords(0, 1))
        assertEquals(ClockFaces.Words("It’s", "twenty-five past three", "in the afternoon"), ClockFaces.inWords(15, 26))
        assertEquals(ClockFaces.Words("It’s", "one o’clock", "at night"), ClockFaces.inWords(1, 2))
    }

    @Test fun `the hour hand moves with the minutes`() {
        assertEquals(105f to 180f, ClockFaces.handAngles(15, 30))
        assertEquals(0f to 0f, ClockFaces.handAngles(0, 0))
    }

    @Test fun `the face wanders a little, to a new place each minute`() {
        val places = (0L until 120L).map { ClockFaces.drift(it) }
        assertTrue(places.all { (x, y) -> kotlin.math.abs(x) <= ClockFaces.DRIFT && kotlin.math.abs(y) <= ClockFaces.DRIFT })
        assertTrue(places.zipWithNext().all { (a, b) -> a != b })
    }

    @Test fun `the house's zone, else the tv's own`() {
        assertEquals(ZoneId.of("America/Chicago"), ClockFaces.zone("America/Chicago"))
        assertEquals(ZoneId.systemDefault(), ClockFaces.zone(""))
        assertEquals(ZoneId.systemDefault(), ClockFaces.zone("Not/AZone"))
    }

    @Test fun `only the changed digits turn`() {
        assertEquals(setOf(3), ClockFaces.turned("9:58", "9:59"))
        assertEquals(setOf(2, 3), ClockFaces.turned("1:59", "1:00"))
        assertEquals(emptySet<Int>(), ClockFaces.turned("9:59", "10:00"))
    }
}
