package app.homeframe.tv

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.session.PlaybackState
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

/**
 * TV time for kids on this TV (#344): the Android side of [KidTimeCount]. The home screen is
 * this app, so it knows the app in front (TvActivity's loop calls [onForeground] every 1.5 s):
 * a counting app's seconds are counted and sent to the server once a minute; a heads-up chip
 * comes [KidTimeInfo.warn_minutes] before the end; at the end, or for a blocked app, an app before
 * the chores, or any app with nobody picked, the TV goes back to its home screen and shows why
 * (the "kid_time" screen, KidTimeUi.kt), and what was playing is stopped, sound and all ([quiet]).
 * Opening an app from Homeframe asks [mayLaunch] first.
 */
object KidTime {
    private const val TAG = "KidTime"
    private const val SAVE_EVERY_MS = 5_000L
    /** How long after coming home a show with no media session is still told to be quiet. */
    private const val QUIET_MS = 15_000L
    const val SCREEN = "kid_time"

    val info = MutableStateFlow<KidTimeInfo?>(null)
    /** Why the TV came home: a [KidVerdict] name, for the screen to say; null: just switching. */
    val reason = MutableStateFlow<KidVerdict?>(null)
    /** The server's last answer to a request from the screen: (op, code), code "" when it worked. */
    val answer = MutableStateFlow<Pair<String, String>?>(null)

    /** The app the TV came home from still may not open: Back on Home stays there. Where Homeframe
     *  isn't the TV's home app, leaving it would show that app again for a moment, each time. */
    val held = MutableStateFlow(false)

    private val count = KidTimeCount()
    private var lastSave = 0L
    private var lastHome = 0L
    /** The app the TV last came home from, and when: its sound is what [quiet] looks for. */
    private var cameFrom = ""
    private var cameAt = 0L
    /** Sessions asked to pause at the last look: one still playing is told to stop. */
    private var paused: Set<String> = emptySet()
    private val main = Handler(Looper.getMainLooper())
    /** Live TV (#310) and Games (#355) play inside this app: told to close when time is up
     *  (LiveTvActivity, GamesActivity). */
    val stopLive = MutableSharedFlow<Unit>(extraBufferCapacity = 1)

    /** Which start of the TV this is: what [SystemClock] counts from. */
    private val boot: Int by lazy {
        runCatching { Settings.Global.getInt(Repo.appContext.contentResolver, Settings.Global.BOOT_COUNT) }.getOrDefault(0)
    }
    private fun now() = KidNow(SystemClock.elapsedRealtime(), SystemClock.uptimeMillis(), System.currentTimeMillis(), boot)

    /** At start, before anything plays (Repo.init): what this TV kept, so a restart offline goes on
     *  from where it was rather than from the cached config's older block (#364). */
    @Synchronized fun restore() {
        val saved = runCatching { json.decodeFromString(KidTimeSaved.serializer(), Prefs.kidTime) }.getOrNull() ?: return
        count.restore(saved)
        info.value = count.info
    }

    /** The config: [cached] is the one kept from before a restart, taken only when it is newer. */
    fun onBundle(b: Bundle, cached: Boolean = false) {
        if (cached && !KidTimeLogic.cachedIsNewer(info.value, b.kid_time)) return
        set(b.kid_time, live = !cached)
    }

    /** A `kid_time` message from the server: the same block as the config's. */
    fun onMessage(obj: JsonObject) = set(runCatching { json.decodeFromJsonElement(KidTimeInfo.serializer(), obj) }.getOrNull(), live = true)

    fun onResult(obj: JsonObject) {
        val ok = obj["ok"]?.jsonPrimitive?.booleanOrNull == true
        val op = obj["op"]?.jsonPrimitive?.contentOrNull ?: ""
        val code = if (ok) "" else obj["code"]?.jsonPrimitive?.contentOrNull ?: "failed"
        synchronized(this) {
            count.onResult(op, obj["id"]?.jsonPrimitive?.contentOrNull ?: "", ok, code)
            info.value = count.info
            save(force = true)
        }
        // the minute's report is nothing the screen asked for
        if (op != "used" && op != "ask") answer.value = op to code
    }

    /** The server is there again (HubClient): what it missed, before anything else. */
    @Synchronized fun onConnected() { count.connected(); tell() }

    /** [live]: straight from the server, so its stamp says what time it is. */
    @Synchronized private fun set(next: KidTimeInfo?, live: Boolean = false) {
        count.onBlock(next, now(), live)
        tell()
        info.value = count.info
        save(force = true)
    }

    /** Kept for a restart: at most every few seconds while counting, at once when [force]d. */
    private fun save(force: Boolean = false) {
        val at = SystemClock.elapsedRealtime()
        if (!force && at - lastSave < SAVE_EVERY_MS) return
        lastSave = at
        Prefs.kidTime = json.encodeToString(KidTimeSaved.serializer(), count.saved())
    }

    /** The viewer's seconds left now, on this TV's clock; null with nobody limited watching. */
    @Synchronized fun leftS(i: KidTimeInfo? = info.value): Long? = count.leftS(now(), i?.viewer ?: "")

    /** The same for one kid on the picker, whoever is watching. */
    @Synchronized fun leftOf(person: String): Long? = count.leftS(now(), person)

    /** The server's time now, whatever this TV's clock says (#367). */
    @Synchronized fun serverNow(): Long = count.serverNow(now())

    private fun verdict(ctx: Context, app: String): KidVerdict =
        KidTimeLogic.verdict(info.value, app, ctx.packageName, leftS() ?: Long.MAX_VALUE, Repo.hubConnected.value)

    /** The launch gate: whether [pkg] may open; when not, the TV shows why instead. */
    fun mayLaunch(ctx: Context, pkg: String): Boolean {
        val v = verdict(ctx, pkg)
        if (KidTimeLogic.mayOpen(v)) return true
        show(ctx, v, now = true)
        return false
    }

    /** The launch gate for Homeframe's own Games screen (#355): an app like the others only where
     *  the house counts games as TV time; otherwise it always opens. */
    fun mayOpenGames(ctx: Context): Boolean =
        mayLaunch(ctx, KidTimeLogic.gamesApp(Repo.bundle.value.games_tv_time, ctx.packageName))

    /**
     * From TvActivity's loop: the app in front now ("" unknown), whether the TV is awake, its
     * [display], and the apps [behind] that are still on screen (picture in picture).
     */
    @Synchronized fun onForeground(ctx: Context, foreground: String, awake: Boolean, display: String = "", behind: Set<String> = emptySet()) {
        val own = ctx.packageName
        val playing = if (info.value == null) emptyList() else MediaControl.sessions(ctx).filter { soundsOn(it.playbackState?.state) }
        val front = KidTimeLogic.inFront(LiveTv.watching.value != null, Games.playing.value,
            Repo.bundle.value.games_tv_time, foreground, own)
        // where Homeframe may not read media sessions (the store build), a sound from anywhere is the corner's
        val corner = playing.firstOrNull { it.packageName in behind }?.packageName
            ?: behind.firstOrNull { info.value != null && !Sessions.canRead(ctx) && !MusicMode.inSession() &&
                ctx.getSystemService(AudioManager::class.java)?.isMusicActive == true }
        val app = KidTimeLogic.watched(front, corner.orEmpty()) { verdict(ctx, it) }
        val step = count.look(now(), app, awake, own, display, Repo.hubConnected.value)
        info.value = count.info
        if (step.asked) { tell(again = true); save(force = true) }
        step.warnS?.let { headsUp(ctx, it) }
        when (step.verdict) {
            KidVerdict.FREE -> Unit
            KidVerdict.COUNTS -> save()
            else -> {
                if (awake) { cameFrom = app; cameAt = SystemClock.elapsedRealtime(); show(ctx, step.verdict) }
                if (step.verdict == KidVerdict.TIME_UP) { count.report(now()); save(force = true) }
            }
        }
        if (count.reportDue(now())) { count.report(now()); save(force = true) }
        tell()
        held.value = info.value != null && cameFrom.isNotEmpty() && !KidTimeLogic.mayOpen(verdict(ctx, cameFrom))
        if (info.value != null) quiet(ctx, playing)
        if (info.value != null && awake && SystemClock.elapsedRealtime() - lastSave > 60_000) save(force = true)
    }

    private fun soundsOn(state: Int?) = state == PlaybackState.STATE_PLAYING || state == PlaybackState.STATE_BUFFERING

    /**
     * A show that plays on after the TV came home is stopped: its media session paused, then told
     * to stop if it is still going at the next look. One with no session to ask (or a TV where
     * Homeframe may not read them: the store build) loses the sound instead: Homeframe takes the
     * audio focus for a moment, which every player must answer by going quiet.
     */
    private fun quiet(ctx: Context, playing: List<android.media.session.MediaController>) {
        val kid = KidTimeLogic.kid(info.value, info.value?.viewer ?: "") != null
        val music = MusicMode.inSession()
        val hush = KidTimeLogic.hush(playing.map { it.packageName }, cameFrom, kid, music, MusicModeLogic.CAST_RECEIVERS) { verdict(ctx, it) }.toSet()
        for (c in playing) if (c.packageName in hush) runCatching {
            Log.i(TAG, "quiet ${c.packageName}")
            if (c.packageName in paused) c.transportControls.stop() else c.transportControls.pause()
        }
        val stuck = hush.filter { it in paused }
        paused = hush
        val recent = cameFrom.isNotEmpty() && SystemClock.elapsedRealtime() - cameAt < QUIET_MS
        if (!Repo.homeVisible.value || music || (hush - stuck.toSet()).isNotEmpty()) return
        if (stuck.isEmpty() && (!recent || KidTimeLogic.mayOpen(verdict(ctx, cameFrom)))) return
        val audio = ctx.getSystemService(AudioManager::class.java) ?: return
        if (!audio.isMusicActive) return
        val ask = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN).setOnAudioFocusChangeListener { }
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build()).build()
        Log.i(TAG, "quiet: audio focus ${audio.requestAudioFocus(ask)}")
        audio.abandonAudioFocusRequest(ask)
    }

    /** "5 minutes of TV left", over whatever is playing (Alerts' info chip). The kid's own, so
     *  even on a TV whose house alerts are off (#364); and where the chip can't draw over the app
     *  in front (no "Display over other apps": the Amazon build, a TV that never granted it), a
     *  toast says it, which Android shows over any app. */
    private fun headsUp(ctx: Context, leftS: Long) {
        val words = AppLanguage.wrap(ctx)
        val name = KidTimeLogic.kid(info.value, info.value?.viewer ?: "")?.name ?: ""
        val title = words.getString(R.string.kid_time_warn_title, name)
        val message = words.resources.getQuantityString(R.plurals.kid_time_minutes_left, KidTimeLogic.minutes(leftS), KidTimeLogic.minutes(leftS))
        main.post {
            Alerts.show(ctx, Alerts.fromCommand(mapOf("key" to "kid-time-warn", "kind" to "info", "seconds" to 12,
                "title" to title, "message" to message)), always = true)
            if (!Repo.homeVisible.value && !OverlayAccess.granted(ctx)) {
                runCatching { android.widget.Toast.makeText(ctx.applicationContext, "$title · $message", android.widget.Toast.LENGTH_LONG).show() }
            }
        }
    }

    /** Back to Homeframe's home, its kid-time screen saying why. From the loop ([now] false) at
     *  most once every few seconds: it sees the app for a moment more while Home comes up. */
    fun show(ctx: Context, why: KidVerdict?, now: Boolean = false) {
        val at = SystemClock.elapsedRealtime()
        reason.value = why
        // Live TV and Games play inside this app: going Home over them is not enough to be sure they stop
        stopLive.tryEmit(Unit)
        if (!now && lastHome > 0 && at - lastHome < 2_500) return
        lastHome = at
        main.post { runCatching { ctx.startActivity(HomeActivity.open(ctx, SCREEN)) }.onFailure { Log.w(TAG, "home: ${it.message}") } }
    }

    // --- what the screen asks the server --------------------------------------------------

    /** Who's watching. With the server away a kid with no PIN still can be, counted here and told
     *  to it later; a PIN needs the server. */
    fun pick(person: String, pin: String = ""): Boolean {
        if (Repo.hubConnected.value && send("viewer", buildJsonObject { put("person", person); if (pin.isNotEmpty()) put("pin", pin) })) return true
        val ok = synchronized(this) { count.pickAway(person).also { info.value = count.info; save(force = true) } }
        if (ok) answer.value = "viewer" to ""
        return ok
    }

    /** A grown-up's minutes more: TV time, or with [kind] "console" console time (#367). */
    fun more(person: String, minutes: Int, pin: String, kind: String = "") = send("more", buildJsonObject {
        put("person", person); put("minutes", minutes); put("pin", pin); if (kind.isNotEmpty()) put("kind", kind)
    })

    fun openGate(person: String, pin: String) = send("gate", buildJsonObject { put("person", person); put("pin", pin) })

    /** What the count owes the server, while it is there: time used, and who's watching. */
    private fun tell(again: Boolean = false) {
        if (again) count.again()
        if (!Repo.hubConnected.value) return
        for (o in count.owed()) {
            val sent = post(o.op, buildJsonObject {
                put("id", o.id)
                o.report?.let { put("person", it.person); put("seconds", it.seconds); put("day", it.day) }
                if (o.person.isNotEmpty()) put("person", o.person)
            })
            if (!sent) return
            count.wired(o)
        }
    }

    private fun send(op: String, extra: JsonObject): Boolean {
        answer.value = null
        return Repo.hubConnected.value && post(op, extra)
    }

    private fun post(op: String, extra: JsonObject): Boolean =
        HubService.instance?.hub?.send(JsonObject(extra + mapOf("type" to JsonPrimitive("kid_time"), "op" to JsonPrimitive(op)))) == true
}
