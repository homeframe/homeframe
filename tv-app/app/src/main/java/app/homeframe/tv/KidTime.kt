package app.homeframe.tv

import android.content.Context
import android.os.Handler
import android.os.Looper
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
import java.time.LocalDate

/**
 * TV time for kids on this TV (#344): the Android side of [KidTimeLogic]. The home screen is
 * this app, so it knows the app in front (TvActivity's loop calls [onForeground] every 1.5 s):
 * a counting app's seconds are counted and sent to the server once a minute; a heads-up chip
 * comes [KidTimeInfo.warn_minutes] before the end; at the end, or for a blocked app, an app before
 * the chores, or any app with nobody picked, the TV goes back to its home screen and shows why
 * (the "kid_time" screen, KidTimeUi.kt). Opening an app from Homeframe asks [mayLaunch] first.
 */
object KidTime {
    private const val TAG = "KidTime"
    private const val SAVE_EVERY_MS = 5_000L
    const val SCREEN = "kid_time"

    val info = MutableStateFlow<KidTimeInfo?>(null)
    /** Why the TV came home: a [KidVerdict] name, for the screen to say; null: just switching. */
    val reason = MutableStateFlow<KidVerdict?>(null)
    /** The server's last answer to a request from the screen: (op, code), code "" when it worked. */
    val answer = MutableStateFlow<Pair<String, String>?>(null)

    /** Time counted and not sent yet, in ms by the TV's local day (#364: offline over midnight). */
    private var unreported: Map<String, Long> = emptyMap()
    private var unconfirmedS = 0L
    /** The server's clock less this TV's (#367): bedtime is the server's time, not this TV's. */
    @Volatile private var skewMs = 0L
    private var lastSave = 0L
    private var lastTick = 0L
    private var lastReport = 0L
    private var lastHome = 0L
    private var warned = ""
    private var wasAwake = true
    private var day = ""
    private val main = Handler(Looper.getMainLooper())
    /** Live TV (#310) and Games (#355) play inside this app: told to close when time is up
     *  (LiveTvActivity, GamesActivity). */
    val stopLive = MutableSharedFlow<Unit>(extraBufferCapacity = 1)

    /** At start, before anything plays (Repo.init): what this TV kept, so a restart offline goes on
     *  from where it was rather than from the cached config's older block (#364). */
    @Synchronized fun restore() {
        val saved = runCatching { json.decodeFromString(KidTimeSaved.serializer(), Prefs.kidTime) }.getOrNull() ?: return
        info.value = saved.info?.takeIf { it.on }
        unreported = saved.unreported
        unconfirmedS = saved.unconfirmed_s
        skewMs = saved.skew_ms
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
        answer.value = (obj["op"]?.jsonPrimitive?.contentOrNull ?: "") to (if (ok) "" else obj["code"]?.jsonPrimitive?.contentOrNull ?: "failed")
    }

    /** [live]: straight from the server, so its stamp says how far off this TV's clock is. */
    @Synchronized private fun set(next: KidTimeInfo?, live: Boolean = false) {
        if (live && next != null && next.at_ms > 0) skewMs = KidTimeLogic.skew(next, System.currentTimeMillis())
        // Somebody else watching now: what was counted is the one before's, sent as theirs.
        val before = info.value
        if (before != null && before.viewer != next?.viewer) {
            report(before.viewer, System.currentTimeMillis())
            unreported = emptyMap()
        }
        // what the server says now counts everything this TV sent it
        unconfirmedS = 0
        info.value = next?.takeIf { it.on }
        save(force = true)
    }

    /** Kept for a restart: at most every few seconds while counting, at once when [force]d. */
    private fun save(force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && now - lastSave < SAVE_EVERY_MS) return
        lastSave = now
        Prefs.kidTime = json.encodeToString(KidTimeSaved.serializer(), KidTimeSaved(info.value, unreported, unconfirmedS, skewMs))
    }

    /** The viewer's seconds left now, on this TV's clock; null with nobody limited watching. */
    @Synchronized fun leftS(i: KidTimeInfo? = info.value): Long? {
        val kid = KidTimeLogic.kid(i, i?.viewer ?: "")?.takeIf { it.limited } ?: return null
        return KidTimeLogic.leftSeconds(kid, unconfirmedS, KidTimeLogic.unreportedSince(unreported, i?.day ?: ""),
            serverNow())
    }

    /** The server's time now, on this TV's clock corrected by the last measured skew (#367). */
    fun serverNow(): Long = KidTimeLogic.serverNow(System.currentTimeMillis(), skewMs)

    private fun verdict(ctx: Context, app: String): KidVerdict =
        KidTimeLogic.verdict(info.value, app, ctx.packageName, leftS() ?: Long.MAX_VALUE)

    /** The launch gate: whether [pkg] may open; when not, the TV shows why instead. */
    fun mayLaunch(ctx: Context, pkg: String): Boolean {
        val v = verdict(ctx, pkg)
        if (KidTimeLogic.mayOpen(v)) return true
        show(ctx, v)
        return false
    }

    /** The launch gate for Homeframe's own Games screen (#355): an app like the others only where
     *  the house counts games as TV time; otherwise it always opens. */
    fun mayOpenGames(ctx: Context): Boolean =
        mayLaunch(ctx, KidTimeLogic.gamesApp(Repo.bundle.value.games_tv_time, ctx.packageName))

    /** From TvActivity's loop: the app in front now ("" unknown), and whether the TV is awake. */
    @Synchronized fun onForeground(ctx: Context, foreground: String, awake: Boolean) {
        val now = System.currentTimeMillis()
        val i = info.value
        val since = if (lastTick == 0L) 0 else now - lastTick
        lastTick = now
        val today = LocalDate.now().toString()
        if (i != null && KidTimeLogic.askAgain(wasAwake, awake, day, today, since)) ask()
        wasAwake = awake; day = today
        if (i == null) { unreported = emptyMap(); return }
        val app = KidTimeLogic.inFront(LiveTv.watching.value != null, Games.playing.value,
            Repo.bundle.value.games_tv_time, foreground, ctx.packageName)
        when (val v = verdict(ctx, app)) {
            KidVerdict.FREE -> Unit
            KidVerdict.COUNTS -> {
                unreported = KidTimeLogic.counted(unreported, today, KidTimeLogic.tick(since, awake))
                val left = leftS() ?: Long.MAX_VALUE
                val key = "${i.viewer}:${i.day}"
                if (KidTimeLogic.shouldWarn(left, i.warn_minutes, warned, key)) { warned = key; headsUp(ctx, left) }
                if (left <= 0) { report(i.viewer, now); save(force = true); show(ctx, KidVerdict.TIME_UP) }
                save()
            }
            else -> if (awake) show(ctx, v)
        }
        if (KidTimeLogic.reportDue(unreported.values.sum(), now - lastReport, leftS() ?: 1L)) report(i.viewer, now)
    }

    /** What was counted, sent as each local day's own: time from before midnight is that day's. */
    private fun report(viewer: String, now: Long) {
        if (viewer.isEmpty() || viewer == KidTimeLogic.ADULT) return
        val day = info.value?.day ?: ""
        var sentAny = false
        for ((on, seconds) in KidTimeLogic.reports(unreported)) {
            if (!send("used", buildJsonObject { put("person", viewer); put("seconds", seconds); put("day", on) })) break
            unreported = KidTimeLogic.sent(unreported, on, seconds)
            // the day before's never counted against this block, so it isn't waited for either
            if (day.isEmpty() || on >= day) unconfirmedS += seconds
            sentAny = true
        }
        if (sentAny) { lastReport = now; save(force = true) }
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

    /** Back to Homeframe's home, its kid-time screen saying why. At most once every few seconds:
     *  the loop sees the app for a moment more while Home comes up. */
    fun show(ctx: Context, why: KidVerdict?) {
        val now = System.currentTimeMillis()
        reason.value = why
        // Live TV and Games play inside this app: going Home over them is not enough to be sure they stop
        stopLive.tryEmit(Unit)
        if (now - lastHome < 3_000) return
        lastHome = now
        main.post { runCatching { ctx.startActivity(HomeActivity.open(ctx, SCREEN)) }.onFailure { Log.w(TAG, "home: ${it.message}") } }
    }

    // --- what the screen asks the server --------------------------------------------------

    fun pick(person: String, pin: String = "") = send("viewer", buildJsonObject {
        put("person", person); if (pin.isNotEmpty()) put("pin", pin)
    })

    /** A grown-up's minutes more: TV time, or with [kind] "console" console time (#367). */
    fun more(person: String, minutes: Int, pin: String, kind: String = "") = send("more", buildJsonObject {
        put("person", person); put("minutes", minutes); put("pin", pin); if (kind.isNotEmpty()) put("kind", kind)
    })

    fun openGate(person: String, pin: String) = send("gate", buildJsonObject { put("person", person); put("pin", pin) })

    /** Nobody is watching yet: the TV woke, or a new day began. */
    fun ask() {
        warned = ""
        send("ask", JsonObject(emptyMap()))
    }

    private fun send(op: String, extra: JsonObject): Boolean {
        answer.value = null
        val msg = JsonObject(extra + mapOf("type" to JsonPrimitive("kid_time"), "op" to JsonPrimitive(op)))
        return HubService.instance?.hub?.send(msg) == true
    }
}
