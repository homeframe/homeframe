package app.homeframe.tv

import androidx.media3.common.DataReader
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.ParsableByteArray
import androidx.media3.extractor.TrackOutput
import org.junit.Assert.assertEquals
import org.junit.Test

class DtsCoreTest {
    private class Recorder : TrackOutput {
        val formats = mutableListOf<String?>()
        var bytes = 0
        var samples = 0
        override fun format(format: Format) { formats += format.sampleMimeType }
        override fun sampleData(input: DataReader, length: Int, allowEndOfInput: Boolean, sampleDataPart: Int): Int =
            input.read(ByteArray(length), 0, length).also { bytes += it }
        override fun sampleData(data: ParsableByteArray, length: Int, sampleDataPart: Int) { data.skipBytes(length); bytes += length }
        override fun sampleMetadata(timeUs: Long, flags: Int, size: Int, offset: Int, cryptoData: TrackOutput.CryptoData?) { samples++ }
    }

    private fun fmt(mime: String) = Format.Builder().setSampleMimeType(mime).setChannelCount(6).setSampleRate(48000).build()

    private fun frame(t: TrackOutput, mime: String, size: Int) {
        t.format(fmt(mime))
        t.sampleData(ParsableByteArray(size), size)
        t.sampleMetadata(0, 0, size, 0, null)
    }

    @Test fun `DTS-HD's extension frames are dropped once the core shows, the core goes on`() {
        val r = Recorder(); val t = DtsCore(r)
        frame(t, MimeTypes.AUDIO_DTS, 100)
        frame(t, MimeTypes.AUDIO_DTS_EXPRESS, 40)
        frame(t, MimeTypes.AUDIO_DTS, 100)
        frame(t, MimeTypes.AUDIO_DTS_HD, 40)
        frame(t, MimeTypes.AUDIO_DTS, 100)
        assertEquals(listOf(MimeTypes.AUDIO_DTS), r.formats)
        assertEquals(3, r.samples)
        assertEquals(300, r.bytes)
    }

    @Test fun `DTS Express alone, and other sound, pass as they are`() {
        val r = Recorder(); val t = DtsCore(r)
        frame(t, MimeTypes.AUDIO_DTS_EXPRESS, 40)
        frame(t, MimeTypes.AUDIO_DTS_EXPRESS, 40)
        assertEquals(listOf(MimeTypes.AUDIO_DTS_EXPRESS), r.formats)
        assertEquals(2, r.samples)
        val e = Recorder(); val a = DtsCore(e)
        frame(a, MimeTypes.AUDIO_E_AC3, 50)
        assertEquals(listOf(MimeTypes.AUDIO_E_AC3), e.formats)
        assertEquals(1, e.samples)
    }
}
