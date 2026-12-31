package app.homeframe.tv

import android.content.Context
import androidx.annotation.OptIn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.media3.common.Player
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
 * TV's own decoders often can't play: Live TV came up silent. The server now converts a Tunarr
 * channel's sound to AC-3 (docs/LIVE-TV-API.md, "Sound conversion"), so a TV sees TrueHD or DTS
 * only when that is off, busy (more than 4 at once) or has no ffmpeg; then a channel with sound
 * the TV can't decode says so. The app ships no software audio decoder, so the extension mode
 * below finds none and changes nothing; it only keeps the TV's decoders and passthrough first.
 */
@OptIn(UnstableApi::class)
object Players {
    @OptIn(UnstableApi::class)
    fun renderers(ctx: Context): DefaultRenderersFactory = DefaultRenderersFactory(ctx)
        .setExtensionRendererMode(DefaultRenderersFactory.EXTENSION_RENDERER_MODE_ON)
        .setEnableDecoderFallback(true)

    @OptIn(UnstableApi::class)
    fun builder(ctx: Context): ExoPlayer.Builder = ExoPlayer.Builder(ctx, renderers(ctx)).setLoadControl(loadControl(ctx))

    /**
     * How much a player holds ahead, by time ([minMs]..[maxMs], Media3's own by default) and never more
     * than [bufferBytes] for this TV's app heap. Media3 sizes a video buffer at 128 MB; a 4K movie on a
     * channel filled a 192 MB heap with it and the player died (OutOfMemoryError on ExoPlayer:Playback,
     * a Shield, 2026-12-25, #377). Every player's load control comes from here, so none drops the cap.
     */
    @OptIn(UnstableApi::class)
    fun loadControl(ctx: Context, minMs: Int = DefaultLoadControl.DEFAULT_MIN_BUFFER_MS, maxMs: Int = DefaultLoadControl.DEFAULT_MAX_BUFFER_MS,
                    playMs: Int = DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_MS,
                    rebufferMs: Int = DefaultLoadControl.DEFAULT_BUFFER_FOR_PLAYBACK_AFTER_REBUFFER_MS): DefaultLoadControl =
        DefaultLoadControl.Builder().setBufferDurationsMs(minMs, maxMs, playMs, rebufferMs)
            .setTargetBufferBytes(bufferBytes(heapMb(ctx))).setPrioritizeTimeOverSizeThresholds(false).build()

    /** This app's heap limit in MB (the TV's dalvik.vm.heapgrowthlimit: 192 on a Shield, less on a 1 GB stick). */
    fun heapMb(ctx: Context): Int = runCatching {
        (ctx.getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager).memoryClass
    }.getOrDefault(0)

    /**
     * At most this much of a stream is held ahead: a quarter of a [heapMb] heap, so a channel and a
     * doorbell's picture over it still leave half of it to the app, between [MIN_BUFFER_BYTES] (a
     * few seconds of 4K) and [BUFFER_BYTES] (tens of seconds). An unknown heap gets the smallest.
     */
    fun bufferBytes(heapMb: Int): Int = (heapMb.toLong() * 1024 * 1024 / 4)
        .coerceIn(MIN_BUFFER_BYTES.toLong(), BUFFER_BYTES.toLong()).toInt()

    /** The most any player holds ahead: tens of seconds of even a 4K movie. */
    const val BUFFER_BYTES = 48 * 1024 * 1024
    /** The least: a few seconds of a 4K movie (a 1 GB TV stick's 96-128 MB heap). */
    const val MIN_BUFFER_BYTES = 16 * 1024 * 1024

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

    /**
     * What a player on a screen does as its screen goes behind another and comes back (#377): stopped
     * (Media3's stop() lets go of everything it has buffered, the stream and its decoders) once the
     * screen can't be seen, prepared again when it can. null: nothing to do. The morning brief's clip
     * kept looping, and a camera grid kept every tile's stream, behind a Live TV channel, so two or
     * more players held buffers in one app heap (OutOfMemoryError on ExoPlayer:Playback, a Shield,
     * 2026-12-25).
     */
    fun onScreen(event: androidx.lifecycle.Lifecycle.Event): Boolean? = when (event) {
        androidx.lifecycle.Lifecycle.Event.ON_STOP -> false
        androidx.lifecycle.Lifecycle.Event.ON_START -> true
        else -> null
    }

    /** A debug build logs the player's tracks and decoders (Media3's EventLogger): which sound it picked, and with what. */
    @OptIn(UnstableApi::class)
    fun logged(player: ExoPlayer): ExoPlayer = player.apply {
        if (BuildConfig.DEBUG) addAnalyticsListener(androidx.media3.exoplayer.util.EventLogger("Players"))
    }
}

/**
 * Stops [players] while their screen is behind another and starts them again when it is back
 * ([Players.onScreen]). The screen's own lifecycle: an activity's, or the alert overlay's.
 */
@Composable
fun StopWhileHidden(vararg players: Player?) {
    val owner = LocalLifecycleOwner.current
    val list = players.filterNotNull()
    DisposableEffect(owner, *players) {
        val watch = LifecycleEventObserver { _, e ->
            when (Players.onScreen(e)) {
                false -> list.forEach { it.stop() }
                // prepare() does nothing to a player that is already prepared (the first ON_START,
                // delivered as the observer is added); after stop() it opens the same stream again
                true -> list.forEach { it.prepare() }
                null -> Unit
            }
        }
        owner.lifecycle.addObserver(watch)
        onDispose { owner.lifecycle.removeObserver(watch) }
    }
}
