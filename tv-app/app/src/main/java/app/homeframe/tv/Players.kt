package app.homeframe.tv

import android.content.Context
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.common.MediaItem
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.hls.DefaultHlsExtractorFactory
import androidx.media3.exoplayer.hls.HlsMediaSource
import androidx.media3.exoplayer.source.MediaSource
import androidx.media3.exoplayer.source.ProgressiveMediaSource
import androidx.media3.extractor.DefaultExtractorsFactory
import androidx.media3.extractor.ts.DefaultTsPayloadReaderFactory

/**
 * Every player in the app starts here. Movies on a Tunarr channel keep their own sound (Tunarr's
 * direct mode passes it through), and most library movies carry TrueHD, DTS or E-AC3, which a
 * TV's own decoders often can't play: Live TV came up silent. With the FFmpeg audio decoder in
 * the build, Media3 still prefers the TV's decoder or passthrough to the receiver, and falls back
 * to FFmpeg only for a format neither can play.
 */
@OptIn(UnstableApi::class)
object Players {
    /** Where Media3 looks for its FFmpeg extension (present only in builds that include it). */
    const val FFMPEG_CLASS = "androidx.media3.decoder.ffmpeg.FfmpegLibrary"

    /** This build can decode audio the TV can't (TrueHD, DTS) in software. */
    val softwareAudio: Boolean by lazy { runCatching { Class.forName(FFMPEG_CLASS) }.isSuccess }

    @OptIn(UnstableApi::class)
    fun renderers(ctx: Context): DefaultRenderersFactory = DefaultRenderersFactory(ctx)
        .setExtensionRendererMode(DefaultRenderersFactory.EXTENSION_RENDERER_MODE_ON)
        .setEnableDecoderFallback(true)

    @OptIn(UnstableApi::class)
    fun builder(ctx: Context): ExoPlayer.Builder = ExoPlayer.Builder(ctx, renderers(ctx)).setLoadControl(
        // Media3 sizes a video buffer at 128 MB; a 4K movie on a channel filled a 192 MB app heap
        // with it and the player died (OutOfMemoryError on a 4K HDR channel, 2026-12-25)
        DefaultLoadControl.Builder().setTargetBufferBytes(BUFFER_BYTES).setPrioritizeTimeOverSizeThresholds(false).build())

    /** At most this much of a stream is held ahead: tens of seconds of even a 4K movie. */
    const val BUFFER_BYTES = 48 * 1024 * 1024

    /**
     * Media3 reads a Blu-ray-style DTS stream (MPEG-TS stream type 0x82, what Tunarr's direct mode
     * passes on from a DTS movie) only when asked: without this the channel had no sound track at
     * all, decoder or not (seen with Media3's EventLogger on a DTS channel, 2026-12-25).
     */
    const val TS_FLAGS = DefaultTsPayloadReaderFactory.FLAG_ENABLE_HDMV_DTS_AUDIO_STREAMS

    /** Is [url] an HLS playlist (Tunarr's channels) rather than a plain stream (the antenna's MPEG-TS)? */
    fun isHls(url: String): Boolean = url.substringBefore('?').substringBefore('#').lowercase().endsWith(".m3u8")

    /** A live channel's source: HLS or a plain transport stream, each reading DTS soundtracks. */
    @OptIn(UnstableApi::class)
    fun liveSource(ctx: Context, url: String): MediaSource {
        val data = DefaultDataSource.Factory(ctx)
        val item = MediaItem.fromUri(url)
        return if (isHls(url)) HlsMediaSource.Factory(data).setExtractorFactory(DtsCore.Hls(DefaultHlsExtractorFactory(TS_FLAGS, true))).createMediaSource(item)
        else ProgressiveMediaSource.Factory(data, DtsCore.Extractors(DefaultExtractorsFactory().setTsExtractorFlags(TS_FLAGS))).createMediaSource(item)
    }

    /**
     * A stream with a picture but no sound this TV can play ([groups]: each track group's type
     * and whether it is supported): no sound track found at all (TrueHD in a transport stream),
     * or only ones nothing here decodes (AC-4 on most TVs).
     */
    fun soundless(groups: List<Pair<Int, Boolean>>): Boolean =
        groups.any { it.first == androidx.media3.common.C.TRACK_TYPE_VIDEO } &&
            groups.none { it.first == androidx.media3.common.C.TRACK_TYPE_AUDIO && it.second }

    /** A debug build logs the player's tracks and decoders (Media3's EventLogger): which sound it picked, and with what. */
    @OptIn(UnstableApi::class)
    fun logged(player: ExoPlayer): ExoPlayer = player.apply {
        if (BuildConfig.DEBUG) addAnalyticsListener(androidx.media3.exoplayer.util.EventLogger("Players"))
    }
}
