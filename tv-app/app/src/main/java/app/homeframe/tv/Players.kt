package app.homeframe.tv

import android.content.Context
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer

/**
 * Every player in the app starts here. Movies on a Tunarr channel keep their own sound (Tunarr's
 * direct mode passes it through), and most library movies carry TrueHD, DTS or E-AC3, which a
 * TV's own decoders often can't play: Live TV came up silent. With the FFmpeg audio decoder in
 * the build, Media3 still prefers the TV's decoder or passthrough to the receiver, and falls back
 * to FFmpeg only for a format neither can play.
 */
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
    fun builder(ctx: Context): ExoPlayer.Builder = ExoPlayer.Builder(ctx, renderers(ctx))

    /** A debug build logs the player's tracks and decoders (Media3's EventLogger): which sound it picked, and with what. */
    @OptIn(UnstableApi::class)
    fun logged(player: ExoPlayer): ExoPlayer = player.apply {
        if (BuildConfig.DEBUG) addAnalyticsListener(androidx.media3.exoplayer.util.EventLogger("Players"))
    }
}
