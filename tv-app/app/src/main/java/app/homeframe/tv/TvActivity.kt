package app.homeframe.tv

import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.media.session.PlaybackState
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

/**
 * What this TV is doing: home, screensaver, or the app in front and whether it's playing.
 * Sent to the server whenever it changes, and every 10 minutes regardless; the server passes
 * it to Home Assistant (the homeframe_tv_activity event, the integration's Activity sensor)
 * and to the other TVs. A house that set up its own webhook for it gets it posted there too.
 */
object TvActivity {
    private val http = OkHttpClient.Builder().addInterceptor(DemoNet).build()
    private val apps = AppFront()
    /** A screensaver is up, ours or another app's (HubService hears it start and stop). */
    @Volatile var dreaming = false
    private var unseen = 0
    private var lastPos = -1L
    private var posChangedAt = 0L

    /**
     * The app in front, from usage events (incremental; the GET_USAGE_STATS appop is granted at install).
     *
     * The query ends a year ahead, not now: a box whose clock was once wrong keeps its current usage
     * interval stamped in the future (the garage Streamer's began "7/10/2027"), and Android leaves the
     * in-memory interval out of any query ending before it begins, so every query came back empty and
     * the Cast receiver was never seen in front of music mode (2026-11-26). Events are still only
     * the ones that happened: nothing is stamped after now on a box with a right clock.
     */
    private fun foregroundApp(ctx: Context): String {
        val usm = ctx.getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val now = System.currentTimeMillis()
        val ev = usm.queryEvents(apps.from(now), now + 366 * 24 * 3600_000L)
        val e = UsageEvents.Event()
        while (ev.hasNextEvent()) {
            ev.getNextEvent(e)
            apps.note(e.packageName.orEmpty(), e.className.orEmpty(), e.eventType)
        }
        return apps.front
    }

    /** Whether Android tells this app which one is in front ("Usage access"): granted over ADB at
     *  install, by hand in the TV's Settings for a store install. */
    fun usageAccess(ctx: Context): Boolean = runCatching {
        val ops = ctx.getSystemService(android.app.AppOpsManager::class.java)
        @Suppress("DEPRECATION")     // unsafeCheckOpNoThrow is Android 10's; this says the same on 9
        ops.checkOpNoThrow(android.app.AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), ctx.packageName) ==
            android.app.AppOpsManager.MODE_ALLOWED
    }.getOrDefault(false)

    /** Whether the TV is on and on this input: "on", "off" or "" (can't tell). The TV's
     *  HDMI hot-plug is the truth, kept by Android as the sticky HDMI_AUDIO_PLUG broadcast
     *  (0 while the TV is off or on another input) and current even while this box sleeps.
     *  (The display mode is no use: the Shield stays at 4K with the TV off.) HA's morning
     *  brief reads it to press the TV's power only when the screen is dark: Harmony's one
     *  power button is a toggle, and it had the TV down as on after the Shield had switched
     *  it off (2026-10-28). */
    fun displayState(ctx: Context): String {
        val filter = android.content.IntentFilter(android.media.AudioManager.ACTION_HDMI_AUDIO_PLUG)
        val sticky = runCatching {
            if (android.os.Build.VERSION.SDK_INT >= 33) ctx.registerReceiver(null, filter, Context.RECEIVER_EXPORTED)
            else ctx.registerReceiver(null, filter)
        }.getOrNull()
        return when (sticky?.getIntExtra(android.media.AudioManager.EXTRA_AUDIO_PLUG_STATE, -1)) {
            1 -> "on"; 0 -> "off"; else -> ""
        }
    }

    suspend fun reportLoop(ctx: Context) = coroutineScope {
        val scope = this
        var last = ""
        var lastSent = 0L
        var lastHook = ""
        var lastHookSent = 0L
        var hookJob: Job? = null
        while (true) {
            delay(1500)                     // quick enough for the movie-lights automation
            val sessions = MediaControl.sessions(ctx)
            // Usage events can still say nothing (a box that refuses them): then the app in front
            // is ours while Home is resumed, else the Cast receiver while it holds a media session.
            val app = MusicModeLogic.foregroundGuess(runCatching { foregroundApp(ctx) }.getOrDefault(""),
                Repo.homeVisible.value, ctx.packageName, sessions.any { it.packageName in MusicModeLogic.CAST_RECEIVERS })
            MusicMode.onForeground(ctx, app)          // the Cast receiver over music mode: take the screen back
            // TV time for kids (#344): count a kid's app, warn, and come home at the end; the
            // screensaver is Homeframe's own, never a kid's app
            val display = displayState(ctx)
            // (Android 9 never says a screen left the display, so nothing is known to be behind)
            // No app named at all (no usage access) and nothing of ours on screen, twice running (one of
            // our screens giving way to the next is neither for a moment): some app, unnamed
            unseen = if (app.isEmpty() && Front.resumed.value == null) unseen + 1 else 0
            KidTime.onForeground(ctx, if (Repo.screensaverActive.value || dreaming) ctx.packageName
                else if (unseen >= 2) KidTimeLogic.UNNAMED else app,
                (ctx.getSystemService(Context.POWER_SERVICE) as android.os.PowerManager).isInteractive, display,
                if (android.os.Build.VERSION.SDK_INT >= 29) apps.behind() else emptySet())
            val session = sessions.let { s -> s.firstOrNull { it.packageName == app } ?: s.firstOrNull { it.playbackState?.state == PlaybackState.STATE_PLAYING } }
            // A true pause vs skipping: scrubbing in Plex/YouTube reports "paused" while the position
            // jumps around. "paused" only once the position has held still for 6 s; until then
            // it's "seeking" (movie lights ignore that).
            val ps = session?.playbackState
            val pos = ps?.position ?: -1L
            val now0 = System.currentTimeMillis()
            if (pos != lastPos) { lastPos = pos; posChangedAt = now0 }
            // Live TV (#310) plays in our own app, with no media session: say so outright
            val liveId = LiveTv.watching.value
            val live = liveId?.let { id -> LiveTv.report(LiveTv.channels.value.firstOrNull { it.id == id }, id,
                AppLanguage.wrap(ctx).getString(R.string.live_row), now0) }
            val media = if (live != null) "playing" else if (ps == null) "" else when (ps.state) {
                PlaybackState.STATE_PLAYING, PlaybackState.STATE_BUFFERING -> "playing"
                PlaybackState.STATE_PAUSED -> if (now0 - posChangedAt < 6_000) "seeking" else "paused"
                PlaybackState.STATE_FAST_FORWARDING, PlaybackState.STATE_REWINDING,
                PlaybackState.STATE_SKIPPING_TO_NEXT, PlaybackState.STATE_SKIPPING_TO_PREVIOUS -> "seeking"
                else -> "idle"
            }
            val home = Repo.homeVisible.value
            val state = when {
                Repo.screensaverActive.value -> "screensaver"
                live != null -> "playing"
                home || app == ctx.packageName -> "home"
                media == "playing" || media == "seeking" -> "playing"     // a skip isn't a pause
                media == "paused" -> "paused"
                else -> "idle"
            }
            val meta = session?.metadata
            val appName = live?.appName ?: if (app.isEmpty()) "" else Apps.label(ctx, app)
            val title = live?.title ?: meta?.description?.title?.toString() ?: ""
            Repo.activity.value = mapOf("state" to state, "app" to appName, "title" to title)
            val report = buildJsonObject {
                put("room", Prefs.room); put("state", state); put("app", app)
                put("app_name", appName)
                put("title", title)
                put("subtitle", live?.subtitle ?: meta?.description?.subtitle?.toString() ?: "")
                put("media_state", media); put("home_visible", JsonPrimitive(home))
                put("display", display)
                put("awake", JsonPrimitive((ctx.getSystemService(Context.POWER_SERVICE) as android.os.PowerManager).isInteractive))
            }
            val body = report.toString()
            val now = System.currentTimeMillis()
            if (body != last || now - lastSent >= 10 * 60_000) {
                val sent = HubService.instance?.hub?.send(JsonObject(report + ("type" to JsonPrimitive("activity")))) == true
                if (sent) { last = body; lastSent = now }
            }
            // the house's own webhook, if it has one (Setup → Network → TVs)
            val hook = Repo.bundle.value.config.activity_webhook
            if (hook.isEmpty() || Prefs.haUrl.isEmpty()) continue
            if (body == lastHook && now - lastHookSent < 10 * 60_000) continue
            // Beside the loop, never in it: a house whose Home Assistant is down held it for the
            // whole timeout, and a kid's minutes with it (#364)
            if (hookJob?.isActive == true) continue
            hookJob = scope.launch(Dispatchers.IO) {
                val ok = runCatching {
                    http.newCall(Request.Builder().url("${Prefs.haUrl}/api/webhook/$hook")
                        .post(body.toRequestBody("application/json".toMediaType())).build()).execute().use { it.isSuccessful }
                }.getOrDefault(false)
                withContext(Dispatchers.Main) { if (ok) { lastHook = body; lastHookSent = now } }
            }
        }
    }
}
