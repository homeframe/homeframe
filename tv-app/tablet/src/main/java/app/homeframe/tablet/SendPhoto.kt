package app.homeframe.tablet

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorSpace
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.ext.SdkExtensions
import android.provider.MediaStore
import android.text.InputType
import android.util.Log
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.Toast
import androidx.core.content.FileProvider
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Send a photo from someone's own app (#400, docs/TABLET-APP.md "Send a photo"): chosen in
 * Android's own photo picker or taken now, then onto every screen, a room's or one. A photo
 * shared from another app comes through [ShareActivity], with the same choices and the same
 * preparation. The server is `POST /api/agent/personal/share` with `to=show`.
 */

/**
 * The photo as it is sent: upright, at most 2048 px, a JPEG with nothing in it but the
 * picture. Drawn again from the file, so where and when it was taken never leave the phone.
 */
object PhotoPrep {
    /** The server takes 25 MB; nothing this small comes near it. */
    private const val QUALITY = 85

    fun jpeg(resolver: ContentResolver, uri: Uri): ByteArray? = jpeg(ImageDecoder.createSource(resolver, uri))
    fun jpeg(file: File): ByteArray? = jpeg(ImageDecoder.createSource(file))

    private fun jpeg(source: ImageDecoder.Source): ByteArray? = try {
        // ImageDecoder turns the picture upright itself, from the file's own note of it.
        val read = ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
            decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            decoder.setTargetColorSpace(ColorSpace.get(ColorSpace.Named.SRGB))
            val (w, h) = PhotoSize.fit(info.size.width, info.size.height)
            if (w != info.size.width || h != info.size.height) decoder.setTargetSize(w, h)
        }
        // A screenshot or a drawing with see-through parts: on white, not black.
        val flat = if (!read.hasAlpha()) read else
            Bitmap.createBitmap(read.width, read.height, Bitmap.Config.ARGB_8888).also {
                Canvas(it).apply { drawColor(Color.WHITE); drawBitmap(read, 0f, 0f, null) }
            }
        ByteArrayOutputStream().use { out -> if (flat.compress(Bitmap.CompressFormat.JPEG, QUALITY, out)) out.toByteArray() else null }
    } catch (e: Exception) {
        Log.w("HfPhoto", "a photo could not be read (${e.javaClass.simpleName})")
        null
    } catch (e: OutOfMemoryError) {
        Log.w("HfPhoto", "a photo was too large to read")
        null
    }
}

/** Where a photo comes from on this phone. */
object PhotoSource {
    /**
     * Android's photo picker (13 and later, and 11 and 12 once Google's system updates
     * brought it): the app is given the one photo picked and never asks for the library.
     * Before that, the system's file chooser for pictures, which gives one file the same way.
     */
    fun pick(): Intent {
        val picker = Build.VERSION.SDK_INT >= 33 ||
            (Build.VERSION.SDK_INT >= 30 && SdkExtensions.getExtensionVersion(Build.VERSION_CODES.R) >= 2)
        return if (picker) Intent(MediaStore.ACTION_PICK_IMAGES).setType("image/*")
        else Intent(Intent.ACTION_GET_CONTENT).setType("image/*").addCategory(Intent.CATEGORY_OPENABLE)
    }

    /** Whether there is a camera, and a camera app to take the photo with. */
    fun canTake(ctx: Context): Boolean = ctx.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY) &&
        Intent(MediaStore.ACTION_IMAGE_CAPTURE).resolveActivity(ctx.packageManager) != null

    private fun dir(ctx: Context): File = File(ctx.cacheDir, "photos").apply { mkdirs() }

    fun file(ctx: Context): File = File(dir(ctx), Outbox.newId() + ".jpg")

    /** What an app closed halfway left behind. */
    fun sweep(ctx: Context) {
        val old = System.currentTimeMillis() - TimeUnit.DAYS.toMillis(1)
        dir(ctx).listFiles()?.filter { it.lastModified() < old }?.forEach { it.delete() }
    }

    /** The phone's camera app, writing the photo to [into] and nowhere else. */
    fun take(ctx: Context, into: File): Intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
        .putExtra(MediaStore.EXTRA_OUTPUT, FileProvider.getUriForFile(ctx, ctx.packageName + ".photos", into))
        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
}

class SendPhotoActivity : SheetActivity() {
    private var choices = QuickChoices()
    private var finding = true
    /** The photo ready to send ([PhotoPrep]), in the app's cache until the sheet closes. */
    private var photo: File? = null
    /** Where the camera app is writing one. */
    private var taking: File? = null
    private var target: String? = null
    private var long = false
    private var caption = ""
    /** The same for every try of one photo: the server shows it once. */
    private var clientId = Outbox.newId()
    private var busy = false
    private var go: Button? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Prefs.init(this)
        if (!Quick.usable(this)) { say(getString(R.string.quick_not_personal)); finish(); return }
        PhotoSource.sweep(this)
        // Android may have closed this sheet while the camera was in front.
        savedInstanceState?.run {
            photo = getString("photo")?.let(::File)?.takeIf { it.exists() }
            taking = getString("taking")?.let(::File)
            target = getString("target")
            long = getBoolean("long")
            caption = getString("caption").orEmpty()
            getString("client_id")?.let { clientId = it }
        }
        choices = Quick.choices()
        finding = choices.screens.isEmpty()
        makeSheet()
        build()
        find()
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putString("photo", photo?.path); out.putString("taking", taking?.path)
        out.putString("target", target); out.putBoolean("long", long)
        out.putString("caption", caption); out.putString("client_id", clientId)
    }

    private fun find() {
        scope.launch {
            val fresh = Quick.refreshChoices(this@SendPhotoActivity) ?: choices
            // Drawn again only for something new: a caption may be being typed.
            val redraw = finding || fresh != choices
            choices = fresh
            finding = false
            if (redraw && !busy) build()
        }
    }

    private fun wide(top: Int = 8, height: Int = WRAP_CONTENT) =
        LinearLayout.LayoutParams(MATCH_PARENT, height).apply { topMargin = dp(top) }

    private fun build() {
        sheet.removeAllViews()
        sheet.addView(title(getString(R.string.photo_title)))
        val shown = photo
        if (shown != null) sheet.addView(ImageView(this).apply {
            contentDescription = getString(R.string.photo_preview)
            scaleType = ImageView.ScaleType.FIT_CENTER
            setImageBitmap(BitmapFactory.decodeFile(shown.path, BitmapFactory.Options().apply { inSampleSize = 2 }))
        }, wide(0, dp(200)))
        sheet.addView(detail(getString(if (shown == null) R.string.photo_choose else R.string.photo_choose_another)) { choose() }, wide())
        if (PhotoSource.canTake(this)) sheet.addView(detail(getString(R.string.photo_take)) { take() }, wide())

        val targets = choices.photoTargets(getString(R.string.photo_everywhere)) { getString(R.string.photo_room, it) }
        when {
            targets.isNotEmpty() -> {
                val field = EditText(this).apply {
                    hint = getString(R.string.photo_caption); textSize = 16f; setTextColor(ink); setHintTextColor(dim)
                    background = getDrawable(R.drawable.hf_field)
                    setPadding(dp(16), dp(12), dp(16), dp(12)); minHeight = dp(48)
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                    filters = arrayOf(android.text.InputFilter.LengthFilter(LibraryPhotos.NOTE_MAX))
                    setText(caption)
                    addTextChangedListener(object : android.text.TextWatcher {
                        override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                        override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
                        override fun afterTextChanged(s: android.text.Editable?) { caption = s?.toString().orEmpty() }
                    })
                }
                sheet.addView(field, wide(12))
                target = showChooser(sheet, targets, target, long, { target = it }, { long = it })
                if (targets.any { it.night }) sheet.addView(line(getString(R.string.photo_night)))
            }
            finding -> sheet.addView(line(getString(R.string.photo_finding), 15f), wide())
            Quick.choicesKnown() -> sheet.addView(line(getString(R.string.share_no_screens), 15f), wide())
            else -> {
                sheet.addView(line(getString(R.string.pick_offline), 15f), wide())
                sheet.addView(quiet(getString(R.string.photo_retry)) { finding = true; build(); find() })
            }
        }
        val send = primary(getString(R.string.photo_send)) { send() }
        send.isEnabled = shown != null && targets.isNotEmpty() && !busy
        go = send
        sheet.addView(row(quiet(getString(R.string.quick_cancel)) { finish() }, send),
            LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { gravity = Gravity.END; topMargin = dp(16) })
    }

    @Suppress("DEPRECATION") // a plain Activity: the result API needs androidx.activity
    private fun choose() {
        if (busy) return
        try { startActivityForResult(PhotoSource.pick(), PICK) } catch (_: ActivityNotFoundException) { say(getString(R.string.photo_unreadable)) }
    }

    /**
     * The phone's camera app takes it. Android wants our own camera permission for that
     * because the app declares it (a room's screen has a camera stream).
     */
    private fun take() {
        if (busy) return
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.CAMERA), ASK_CAMERA); return
        }
        val into = PhotoSource.file(this)
        taking = into
        @Suppress("DEPRECATION")
        runCatching { startActivityForResult(PhotoSource.take(this, into), TAKE) }.onFailure {
            taking = null
            Log.w("HfPhoto", "no camera app (${it.javaClass.simpleName})")
            say(getString(R.string.photo_camera_off))
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != ASK_CAMERA || grantResults.isEmpty()) return
        if (grantResults[0] == PackageManager.PERMISSION_GRANTED) take() else say(getString(R.string.photo_camera_off))
    }

    @Deprecated("A plain Activity's results")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION") super.onActivityResult(requestCode, resultCode, data)
        if (isFinishing) return
        val taken = taking.takeIf { requestCode == TAKE }
        if (requestCode == TAKE) taking = null
        // Nothing chosen: the photo before it stays.
        if (resultCode != Activity.RESULT_OK) { taken?.delete(); return }
        val picked = data?.data.takeIf { requestCode == PICK }
        if (taken == null && picked == null) return
        scope.launch {
            val ready = withContext(Dispatchers.IO) {
                val jpeg = if (taken != null) PhotoPrep.jpeg(taken) else PhotoPrep.jpeg(contentResolver, picked!!)
                taken?.delete()
                jpeg?.let { PhotoSource.file(this@SendPhotoActivity).apply { writeBytes(it) } }
            }
            if (ready == null) { say(getString(R.string.photo_unreadable)); return@launch }
            photo?.delete()
            photo = ready
            // Another photo is another send; the same one tried again is not.
            clientId = Outbox.newId()
            build()
        }
    }

    private fun send() {
        val file = photo ?: return
        val to = target ?: return
        if (busy) return
        busy = true; go?.isEnabled = false
        val app = applicationContext
        scope.launch {
            val seconds = if (long) choices.showLong else choices.showShort
            val (status, answer) = Personal.client().share(file, "image/jpeg", "photo.jpg", PhotoSent.fields(to, seconds, caption, clientId))
            busy = false
            when (OutboxPolicy.outcome(status)) {
                Outcome.SENT -> { Toast.makeText(app, sentWords(PhotoSent.from(answer)), Toast.LENGTH_LONG).show(); finish() }
                Outcome.DROP -> { go?.isEnabled = true; say(getString(R.string.pick_failed, Outbox.detail(answer).orEmpty())) }
                // "Now" cannot wait for a connection: nothing is kept for later.
                Outcome.RETRY -> { go?.isEnabled = true; say(Outbox.detail(answer) ?: getString(R.string.pick_offline)) }
            }
        }
    }

    override fun onDestroy() {
        if (isFinishing) { photo?.delete(); taking?.delete() }
        super.onDestroy()
    }

    private companion object {
        const val PICK = 41
        const val TAKE = 42
        const val ASK_CAMERA = 43
    }
}
