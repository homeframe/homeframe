package app.homeframe.tablet

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.media.Image
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Log
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.gesturerecognizer.GestureRecognizer
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Hand gestures on the front camera (#241; [GestureTracker] decides what counts), with
 * MediaPipe Tasks' Gesture Recognizer and its canned model (hand landmarks and seven
 * gestures; Apache-2.0, in the app's assets: nothing is downloaded and nothing phones
 * home). It reads the frames [FaceSense] already takes, as presence does
 * ([PresenceSense]): our own low-rate camera, never the security stream's session.
 *
 * A frame due for a look ([due]) is shrunk to a small upright picture in memory on the
 * face thread and the camera's image given back at once; the recognizer runs on its
 * own thread. A frame that comes while the last is still being looked at is skipped.
 * The picture is dropped after the look; nothing is stored or sent, only the name of a
 * gesture once it counts ([onGesture]).
 */
@SuppressLint("StaticFieldLeak") // holds the application context only
object GestureSense {
    private const val TAG = "HfGesture"
    private const val MODEL = "gesture_recognizer.task"
    private const val RETRY_MS = 60_000L

    private val thread by lazy { HandlerThread("hf-gesture").apply { start() } }
    private val handler by lazy { Handler(thread.looper) }

    @Volatile private var app: Context? = null
    @Volatile private var intervalMs = GestureConfig().intervalMs
    /** A gesture counted. On the gesture thread. */
    @Volatile var onGesture: ((Gesture) -> Unit)? = null
    private val busy = AtomicBoolean(false)

    // The face thread only.
    private var lastLook = Long.MIN_VALUE / 2
    private var yBuf = ByteArray(0)
    private var uBuf = ByteArray(0)
    private var vBuf = ByteArray(0)

    // The gesture thread only.
    private var recognizer: GestureRecognizer? = null
    private var failedAt = Long.MIN_VALUE / 2
    private var bitmap: Bitmap? = null
    private val tracker = GestureTracker()

    fun init(ctx: Context) {
        if (app == null) app = ctx.applicationContext
    }

    fun rate(fps: Double) { intervalMs = (1000.0 / fps.coerceIn(GestureConfig.MIN_FPS, GestureConfig.MAX_FPS)).toLong() }

    /** A frame is due and the recognizer is free. On the face thread. */
    fun due(now: Long): Boolean = !busy.get() && now - lastLook >= intervalMs

    /** Take what the recognizer needs from [image] (the caller closes it). On the face thread. */
    fun frame(image: Image, rotation: Int, now: Long) {
        lastLook = now
        val rgb = try {
            val planes = image.planes
            yBuf = copy(planes[0].buffer.duplicate(), yBuf)
            uBuf = copy(planes[1].buffer.duplicate(), uBuf)
            vBuf = copy(planes[2].buffer.duplicate(), vBuf)
            PresenceFrame.rgb(
                yBuf, planes[0].rowStride, uBuf, vBuf, planes[1].rowStride, planes[1].pixelStride,
                image.width, image.height, rotation,
            )
        } catch (e: Exception) {
            null
        } ?: return
        if (!busy.compareAndSet(false, true)) return
        handler.post {
            try { look(rgb, now) } finally { busy.set(false) }
        }
    }

    /** Gestures stopped: forget the hand and free the recognizer. */
    fun stop() {
        handler.post {
            tracker.reset()
            runCatching { recognizer?.close() }
            recognizer = null
            bitmap?.recycle()
            bitmap = null
        }
    }

    private fun copy(buf: java.nio.ByteBuffer, into: ByteArray): ByteArray {
        val out = if (into.size < buf.remaining()) ByteArray(buf.remaining()) else into
        buf.get(out, 0, buf.remaining())
        return out
    }

    private fun look(rgb: PresenceFrame.Rgb, at: Long) {
        val rec = recognizer() ?: return
        var bmp = bitmap
        if (bmp == null || bmp.width != rgb.width || bmp.height != rgb.height) {
            bmp?.recycle()
            bmp = Bitmap.createBitmap(rgb.width, rgb.height, Bitmap.Config.ARGB_8888)
            bitmap = bmp
        }
        bmp!!.setPixels(rgb.pixels, 0, rgb.width, 0, 0, rgb.width, rgb.height)
        val frame = try {
            val r = rec.recognize(BitmapImageBuilder(bmp).build())
            val best = r.gestures().firstOrNull()?.maxByOrNull { it.score() }
            val hand = r.landmarks().firstOrNull()?.map { it.x() to it.y() }
            HandFrame(at, best?.categoryName(), best?.score() ?: 0f, hand)
        } catch (e: Exception) {
            Log.w(TAG, "recognizer failed (${e.javaClass.simpleName})")
            return
        }
        tracker.frame(frame)?.let { g ->
            Log.i(TAG, "gesture: ${g.wire}")
            onGesture?.invoke(g)
        }
    }

    /** The recognizer, made the first time it is needed; a failure is tried again after a minute. */
    private fun recognizer(): GestureRecognizer? {
        recognizer?.let { return it }
        val ctx = app ?: return null
        val now = SystemClock.elapsedRealtime()
        if (now - failedAt < RETRY_MS) return null
        return try {
            val options = GestureRecognizer.GestureRecognizerOptions.builder()
                .setBaseOptions(BaseOptions.builder().setModelAssetPath(MODEL).setDelegate(Delegate.CPU).build())
                .setRunningMode(RunningMode.IMAGE)
                .setNumHands(1)
                .build()
            GestureRecognizer.createFromOptions(ctx, options).also { recognizer = it; Log.i(TAG, "recognizer ready") }
        } catch (e: Throwable) {
            // A missing native library is an Error, not an Exception: no crash for a sense.
            failedAt = now
            Log.w(TAG, "recognizer would not start (${e.javaClass.simpleName})")
            null
        }
    }
}
