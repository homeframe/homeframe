package app.homeframe.tablet

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Log
import java.io.File
import java.security.KeyStore
import java.security.UnrecoverableKeyException
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put

/**
 * The person's own PIN behind their fingerprint or face (#400), for what the house asks a
 * PIN for; the iPhone app's PinVault, with its rules.
 *
 * A finger here never says "it was fine" to anybody: all it does is release the PIN they
 * typed once, which then goes to the server and is checked there as if typed again, wrong
 * tries and lockout included (backend api/panel_ws/services.py). It is kept only
 *
 * - after they typed it, the server took it and said it is their own (never another
 *   adult's typed on a kid's phone), and they said yes when the app asked;
 * - sealed by a key that Android's keystore makes and never gives out ([KeystorePin]).
 *
 * It is let go of when the PIN is changed or removed on the server ([check]: the server's
 * mark of it changed or went), when the server calls it wrong, when the app is unpaired or
 * becomes a room's screen, and in the settings. Nothing of it is ever logged.
 */
class PinVault(private val store: PinStore) {
    /** Counts the times it was let go: what was under way then keeps and opens nothing. */
    private var let = 0

    /** A PIN is kept, and its key still opens (another finger or face since ends it). */
    @get:Synchronized val kept: Boolean get() = opening() != null

    val able: Boolean get() = store.able

    /** They said "Not now": not asked again, until the settings ask for it. */
    var declined: Boolean
        get() = store.declined
        set(v) { store.declined = v }

    @Synchronized fun offers(pin: String, mark: String): Boolean =
        mark.isNotEmpty() && isPin(pin) && !declined && !(record()?.mark == mark && kept) && able

    /** A PIN about to be kept: [cipher] seals it once the finger or face was seen. */
    class Sealing(val cipher: Cipher, internal val at: Int)

    /** A kept PIN about to be read: [cipher] opens it once the finger or face was seen. */
    class Opening(val cipher: Cipher, internal val record: SealedPin)

    /** A new key for a new PIN; null when this phone cannot make one. */
    @Synchronized fun sealing(): Sealing? {
        forget()
        return store.sealer()?.let { Sealing(it, let) }
    }

    @Synchronized fun keep(pin: String, mark: String, sealing: Sealing): Boolean {
        if (sealing.at != let || mark.isEmpty() || !isPin(pin)) return false
        val sealed = runCatching {
            sealing.cipher.updateAAD(mark.toByteArray())
            SealedPin(mark, sealing.cipher.iv, sealing.cipher.doFinal(pin.toByteArray()))
        }.getOrNull()
        if (sealed != null && store.write(sealed.text())) return true
        forget()
        return false
    }

    @Synchronized fun opening(): Opening? {
        val record = record() ?: return null
        return when (val key = store.opener(record.iv)) {
            is PinKey.Ready -> Opening(key.cipher, record)
            PinKey.Gone -> { forget(); null }
            PinKey.Unsure -> null
        }
    }

    /** The PIN, by the cipher the finger or face unlocked; null if it was let go of meanwhile. */
    @Synchronized fun open(opening: Opening, unlocked: Cipher): String? {
        if (record() != opening.record) return null
        return runCatching {
            unlocked.updateAAD(opening.record.mark.toByteArray())
            String(unlocked.doFinal(opening.record.sealed))
        }.getOrNull()?.takeIf(::isPin)
    }

    /** What the server says of their PIN now (`own_pin` in `GET /api/agent/personal`). */
    @Synchronized fun check(mark: String?) {
        val was = store.read() ?: return
        if (SealedPin.from(was)?.mark != mark) forget()
    }

    @Synchronized fun forget() {
        let++
        store.clear()
    }

    private fun record(): SealedPin? = store.read()?.let { SealedPin.from(it) }

    companion object {
        fun isPin(text: String): Boolean = text.length in 4..12 && text.all { it in '0'..'9' }
    }
}

/** The PIN as it is stored: useless without the key. [mark] is the server's, and sealed in with it. */
class SealedPin(val mark: String, val iv: ByteArray, val sealed: ByteArray) {
    fun text(): String = buildJsonObject {
        put("mark", mark)
        put("iv", Base64.getEncoder().encodeToString(iv))
        put("sealed", Base64.getEncoder().encodeToString(sealed))
    }.toString()

    override fun equals(other: Any?) = other is SealedPin && mark == other.mark && iv.contentEquals(other.iv) && sealed.contentEquals(other.sealed)
    override fun hashCode() = sealed.contentHashCode()

    companion object {
        fun from(text: String): SealedPin? = runCatching {
            val o = json.parseToJsonElement(text).jsonObject
            fun bytes(key: String) = Base64.getDecoder().decode(o.str(key)!!).also { check(it.isNotEmpty()) }
            SealedPin(o.str("mark")!!.also { check(it.isNotEmpty()) }, bytes("iv"), bytes("sealed"))
        }.getOrNull()
    }
}

/** The key that opens the PIN, as it is found. */
sealed interface PinKey {
    class Ready(val cipher: Cipher) : PinKey
    /** Android threw it away: a finger or face was added, or the screen lock was removed. */
    data object Gone : PinKey
    /** The keystore did not answer: not known to be gone. */
    data object Unsure : PinKey
}

/** Where the sealed PIN and its key are ([KeystorePin]; a plain key in the tests). */
interface PinStore {
    /** A strong fingerprint or face is enrolled, and can be asked for here. */
    val able: Boolean
    var declined: Boolean
    fun sealer(): Cipher?
    fun opener(iv: ByteArray): PinKey
    fun read(): String?
    fun write(text: String): Boolean
    /** The sealed PIN and its key, gone. */
    fun clear()
}

/**
 * Android's keystore: an AES key made in the phone's secure hardware that never leaves it.
 * Every single use needs a strong (Class 3) fingerprint or face, shown for that very use
 * (the cipher rides in the prompt's CryptoObject): without the match the key does nothing,
 * whatever this code would like. Never a weaker face unlock, never the phone's own PIN or
 * pattern: the PIN's own field is the other way in. A finger or face added later ends the
 * key. The sealed PIN is in the app's no-backup folder: in no backup and on no other phone,
 * where it could not be opened anyway.
 */
class KeystorePin(ctx: Context) : PinStore {
    private val app = ctx.applicationContext
    private val file = File(app.noBackupFilesDir, "own-pin")

    override val able: Boolean get() =
        if (Build.VERSION.SDK_INT >= 30) strong(app) == BiometricManager.BIOMETRIC_SUCCESS
        // Before Android 11 nothing says whether what is enrolled is strong; the keystore
        // refuses to make such a key when it is not.
        else possible(app) && runCatching { make(PROBE) }.isSuccess.also { runCatching { keys().deleteEntry(PROBE) } }

    override var declined: Boolean
        get() { Prefs.init(app); return Prefs.pinDeclined }
        set(v) { Prefs.init(app); Prefs.pinDeclined = v }

    private fun keys(): KeyStore = KeyStore.getInstance(PROVIDER).apply { load(null) }

    private fun make(alias: String): SecretKey = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER).apply {
        init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
            // Zero seconds: for every use. Before Android 11 that is what a key asks for when
            // nothing else is said, and only a strong fingerprint or face answers it.
            .apply { if (Build.VERSION.SDK_INT >= 30) setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG) }
            .build())
    }.generateKey()

    override fun sealer(): Cipher? = runCatching {
        Cipher.getInstance(CIPHER).apply { init(Cipher.ENCRYPT_MODE, make(ALIAS)) }
    }.onFailure { Log.w(TAG, "no key for the PIN (${it.javaClass.simpleName})") }.getOrNull()

    override fun opener(iv: ByteArray): PinKey = try {
        val key = keys().getKey(ALIAS, null) as? SecretKey
        if (key == null) PinKey.Gone
        else PinKey.Ready(Cipher.getInstance(CIPHER).apply { init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, iv)) })
    } catch (_: KeyPermanentlyInvalidatedException) {
        PinKey.Gone
    } catch (_: UnrecoverableKeyException) {
        PinKey.Gone
    } catch (e: Exception) {
        Log.w(TAG, "the PIN's key did not answer (${e.javaClass.simpleName})")
        PinKey.Unsure
    }

    override fun read(): String? = runCatching { if (file.exists()) file.readText() else null }.getOrNull()
    override fun write(text: String): Boolean = runCatching { file.writeText(text) }.isSuccess

    override fun clear() {
        runCatching { file.delete() }
        runCatching { keys().deleteEntry(ALIAS) }
    }

    companion object {
        private const val TAG = "HfPin"
        private const val PROVIDER = "AndroidKeyStore"
        private const val ALIAS = "homeframe-own-pin"
        private const val PROBE = "homeframe-own-pin-probe"
        private const val CIPHER = "AES/GCM/NoPadding"

        @androidx.annotation.RequiresApi(30)
        private fun strong(ctx: Context): Int = ctx.getSystemService(BiometricManager::class.java)
            ?.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) ?: BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE

        /** Whether this phone could ever do it: without the hardware the page is not told of it at all. */
        fun possible(ctx: Context): Boolean = when {
            // Security updates wanted, nothing enrolled, busy: it may yet. Any other answer: it cannot.
            Build.VERSION.SDK_INT >= 30 -> strong(ctx) in setOf(BiometricManager.BIOMETRIC_SUCCESS,
                BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED, BiometricManager.BIOMETRIC_ERROR_HW_UNAVAILABLE)
            Build.VERSION.SDK_INT >= 29 -> @Suppress("DEPRECATION")
                (ctx.getSystemService(BiometricManager::class.java)?.canAuthenticate()
                    ?: BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE) != BiometricManager.BIOMETRIC_ERROR_NO_HARDWARE
            else -> ctx.packageManager.hasSystemFeature(PackageManager.FEATURE_FINGERPRINT)
        }
    }
}

/**
 * The bridge's `biometric` (docs/APP-MODE.md): what the board's page asks of the vault. Only
 * ever reached from the server's own page in the main frame of someone's own app
 * ([AppBridge.mayAsk], in [PersonalActivity]).
 */
class PinDesk(private val activity: Activity, private val vault: PinVault) {
    /** One thing at a time: the prompt or the question on the glass. */
    private var busy = false
    private var cancel: CancellationSignal? = null
    private var question: AlertDialog? = null

    fun answer(ask: AppBridge.Request, say: (String) -> Unit) {
        fun done(ok: Boolean, result: kotlinx.serialization.json.JsonElement? = null, error: String? = null) =
            say(AppBridge.reply(ask.id, ok, result, error))
        when (ask.args["action"]) {
            "status" -> done(true, AppBridge.pinStatus(vault.kept, activity.getString(R.string.pin_use)))
            "unlock" -> {
                val opening = if (busy) null else vault.opening()
                if (opening == null) { done(false, error = "cancelled"); return } // us-spelling: ignore
                prompt(opening.cipher, ask.args["reason"].orEmpty()) { cipher ->
                    val pin = cipher?.let { vault.open(opening, it) }
                    if (pin == null) done(false, error = "cancelled") else done(true, AppBridge.pinSecret(pin)) // us-spelling: ignore
                }
            }
            "offer" -> {
                val pin = ask.args["secret"].orEmpty()
                val mark = ask.args["mark"].orEmpty()
                if (busy || !vault.offers(pin, mark)) { done(false, error = "not offered"); return }
                offer(pin, mark) { kept -> done(kept, error = if (kept) null else "cancelled") } // us-spelling: ignore
            }
            "forget" -> { vault.forget(); done(true) }
            else -> done(false, error = "unknown")
        }
    }

    /** Asked by the app itself, so no page can have a PIN kept by saying so. */
    private fun offer(pin: String, mark: String, done: (Boolean) -> Unit) {
        busy = true
        var answered = false
        question = AlertDialog.Builder(activity)
            .setTitle(R.string.pin_offer_title)
            .setMessage(R.string.pin_offer_detail)
            .setPositiveButton(R.string.pin_use) { _, _ ->
                answered = true
                busy = false
                val sealing = vault.sealing()
                if (sealing == null) { done(false); return@setPositiveButton }
                prompt(sealing.cipher, "") { cipher ->
                    val kept = cipher != null && vault.keep(pin, mark, PinVault.Sealing(cipher, sealing.at))
                    // Canceled: its key is of no use to anybody.
                    if (!kept) vault.forget()
                    done(kept)
                }
            }
            .setNegativeButton(R.string.pin_not_now) { _, _ -> answered = true; busy = false; vault.declined = true; done(false) }
            // Back, or the board going away: no answer, so it may ask another time.
            .setOnDismissListener { question = null; if (!answered) { busy = false; done(false) } }
            .show()
    }

    private fun prompt(cipher: Cipher, reason: String, done: (Cipher?) -> Unit) {
        busy = true
        val signal = CancellationSignal()
        cancel = signal
        var finished = false
        fun finish(unlocked: Cipher?) {
            if (finished) return
            finished = true; busy = false; cancel = null
            done(unlocked)
        }
        runCatching {
            BiometricPrompt.Builder(activity)
                .setTitle(activity.getString(R.string.pin_prompt))
                .apply { reason.trim().take(200).takeIf { it.isNotEmpty() }?.let { setDescription(it) } }
                .apply { if (Build.VERSION.SDK_INT >= 30) setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG) }
                .setNegativeButton(activity.getString(R.string.quick_cancel), activity.mainExecutor) { _, _ -> finish(null) }
                .build()
                .authenticate(BiometricPrompt.CryptoObject(cipher), signal, activity.mainExecutor,
                    object : BiometricPrompt.AuthenticationCallback() {
                        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) = finish(result.cryptoObject?.cipher)
                        // Canceled, locked out after wrong tries, no sensor: the field is there to type in.
                        override fun onAuthenticationError(code: Int, words: CharSequence?) = finish(null)
                    })
        }.onFailure { Log.w("HfPin", "no prompt (${it.javaClass.simpleName})"); finish(null) }
    }

    /** The board is not in front anymore: nothing of this stays up. */
    fun close() {
        question?.dismiss()
        cancel?.cancel()
    }
}

/** The app's settings: off, on, or asked again. Only where there is a finger or face to use. */
internal fun PersonalSettingsActivity.pinSection(box: android.widget.LinearLayout) {
    val vault = Personal.pinVault(this)
    val kept = vault.kept
    if (!kept && !vault.able) return
    box.addView(heading(getString(R.string.pin_settings)))
    when {
        kept -> box.addView(button(getString(R.string.pin_stop)) {
            vault.forget()
            // Turned off here: not offered again by itself either.
            vault.declined = true
            refresh()
        })
        vault.declined -> box.addView(button(getString(R.string.pin_offer_again)) { vault.declined = false; refresh() })
        else -> box.addView(text(getString(R.string.pin_settings_how), 15f, PersonalActivity.TEXT))
    }
    box.addView(text(getString(R.string.pin_settings_detail), 15f))
}
