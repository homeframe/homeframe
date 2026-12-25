package app.homeframe.tv

import androidx.annotation.OptIn
import androidx.media3.common.C
import androidx.media3.common.DataReader
import androidx.media3.common.Format
import androidx.media3.common.MimeTypes
import androidx.media3.common.util.ParsableByteArray
import androidx.media3.common.util.TimestampAdjuster
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.analytics.PlayerId
import androidx.media3.exoplayer.hls.DefaultHlsExtractorFactory
import androidx.media3.exoplayer.hls.HlsExtractorFactory
import androidx.media3.exoplayer.hls.HlsMediaChunkExtractor
import androidx.media3.extractor.Extractor
import androidx.media3.extractor.ExtractorInput
import androidx.media3.extractor.ExtractorOutput
import androidx.media3.extractor.ExtractorsFactory
import androidx.media3.extractor.PositionHolder
import androidx.media3.extractor.SeekMap
import androidx.media3.extractor.TrackOutput
import java.io.EOFException

/**
 * A DTS-HD movie's sound (DTS-HD Master Audio, most of the library's DTS) in a transport stream
 * is a DTS core with an extension substream after each frame. Media3's DTS reader hands both on
 * as samples of their own and labels the extension "DTS Express", so the track's format flips
 * every frame and the FFmpeg decoder, which knows plain DTS, gives up (an NPE in its
 * constructor, seen on a DTS-HD channel, 2026-12-25). The core alone is the whole 5.1 mix the TV
 * plays: once a track has shown a core, its extension samples are dropped here. A track that is
 * only an extension (real DTS Express) is left as it is.
 */
@OptIn(UnstableApi::class)
class DtsCore(private val out: TrackOutput) : TrackOutput {
    private var sent: Format? = null
    private var sawCore = false
    private var dropping = false
    private val scratch = ByteArray(4096)

    override fun format(format: Format) {
        val mime = format.sampleMimeType
        if (mime == MimeTypes.AUDIO_DTS) sawCore = true
        dropping = sawCore && (mime == MimeTypes.AUDIO_DTS_EXPRESS || mime == MimeTypes.AUDIO_DTS_HD)
        if (dropping) return
        if (format != sent) { sent = format; out.format(format) }
    }

    override fun sampleData(input: DataReader, length: Int, allowEndOfInput: Boolean, sampleDataPart: Int): Int {
        if (!dropping) return out.sampleData(input, length, allowEndOfInput, sampleDataPart)
        val read = input.read(scratch, 0, minOf(length, scratch.size))
        if (read == C.RESULT_END_OF_INPUT && !allowEndOfInput) throw EOFException()
        return read
    }

    override fun sampleData(data: ParsableByteArray, length: Int, sampleDataPart: Int) {
        if (dropping) data.skipBytes(length) else out.sampleData(data, length, sampleDataPart)
    }

    override fun sampleMetadata(timeUs: Long, flags: Int, size: Int, offset: Int, cryptoData: TrackOutput.CryptoData?) {
        if (!dropping) out.sampleMetadata(timeUs, flags, size, offset, cryptoData)
    }

    /** An extractor's output whose sound tracks go through [DtsCore]. */
    class Output(private val out: ExtractorOutput) : ExtractorOutput {
        override fun track(id: Int, type: Int): TrackOutput =
            out.track(id, type).let { if (type == C.TRACK_TYPE_AUDIO) DtsCore(it) else it }
        override fun endTracks() = out.endTracks()
        override fun seekMap(seekMap: SeekMap) = out.seekMap(seekMap)
    }

    /** Media3's own extractors (the antenna's transport stream among them), each writing through [Output]. */
    class Extractors(private val inner: ExtractorsFactory) : ExtractorsFactory {
        override fun createExtractors(): Array<Extractor> = inner.createExtractors().map { Wrapped(it) }.toTypedArray()
        override fun createExtractors(uri: android.net.Uri, responseHeaders: Map<String, List<String>>): Array<Extractor> =
            inner.createExtractors(uri, responseHeaders).map { Wrapped(it) }.toTypedArray()
    }

    private class Wrapped(private val e: Extractor) : Extractor {
        override fun sniff(input: ExtractorInput) = e.sniff(input)
        override fun init(output: ExtractorOutput) = e.init(Output(output))
        override fun read(input: ExtractorInput, seekPosition: PositionHolder) = e.read(input, seekPosition)
        override fun seek(position: Long, timeUs: Long) = e.seek(position, timeUs)
        override fun release() = e.release()
        override fun getUnderlyingImplementation(): Extractor = e.underlyingImplementation
    }

    /** Media3's HLS extractors (Tunarr's channels), each writing through [Output]. */
    class Hls(private val inner: DefaultHlsExtractorFactory) : HlsExtractorFactory {
        override fun createExtractor(uri: android.net.Uri, format: Format, muxedCaptionFormats: List<Format>?,
                                     timestampAdjuster: TimestampAdjuster, responseHeaders: Map<String, List<String>>,
                                     sniffingExtractorInput: ExtractorInput, playerId: PlayerId): HlsMediaChunkExtractor =
            Chunk(inner.createExtractor(uri, format, muxedCaptionFormats, timestampAdjuster, responseHeaders, sniffingExtractorInput, playerId))

        override fun getOutputTextFormat(sourceFormat: Format): Format = inner.getOutputTextFormat(sourceFormat)
        override fun setSubtitleParserFactory(subtitleParserFactory: androidx.media3.extractor.text.SubtitleParser.Factory): HlsExtractorFactory =
            apply { inner.setSubtitleParserFactory(subtitleParserFactory) }
        override fun experimentalParseSubtitlesDuringExtraction(parseSubtitlesDuringExtraction: Boolean): HlsExtractorFactory =
            apply { inner.experimentalParseSubtitlesDuringExtraction(parseSubtitlesDuringExtraction) }
    }

    private class Chunk(private val c: HlsMediaChunkExtractor) : HlsMediaChunkExtractor {
        override fun init(extractorOutput: ExtractorOutput) = c.init(Output(extractorOutput))
        override fun read(extractorInput: ExtractorInput) = c.read(extractorInput)
        override fun isPackedAudioExtractor() = c.isPackedAudioExtractor
        override fun isReusable() = c.isReusable
        override fun recreate(): HlsMediaChunkExtractor = Chunk(c.recreate())
        override fun onTruncatedSegmentParsed() = c.onTruncatedSegmentParsed()
    }
}
