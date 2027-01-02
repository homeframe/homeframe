package app.homeframe.tablet

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlarmManager
import android.app.AlertDialog
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.format.DateFormat
import android.text.format.DateUtils
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlin.math.abs
import kotlin.math.roundToLong

/** One of the house's timers as this phone shows it, its end on this phone's own clock. */
data class PhoneTimer(
    val id: String, val title: String, val state: String, val endsAt: Long, val remaining: Int,
    val mine: Boolean, val add: Boolean, val pause: Boolean, val stop: Boolean,
) {
    fun json(): JsonObject = buildJsonObject {
        put("id", id); put("title", title); put("state", state); put("ends_at", endsAt); put("remaining", remaining)
        put("mine", mine); put("add", add); put("pause", pause); put("stop", stop)
    }
}

/**
 * The house's timers on someone's own phone (#400, docs/APP-MODE.md "Timers"; the server's
 * half is backend panels/timers.py, the one truth). What of them this phone shows, and what
 * an answer of the server's changes: pure, for the tests.
 */
object TimerPolicy {
    const val OFF = "off"
    const val MINE = "mine"
    const val ALL = "all"
    const val RUNNING = "running"
    const val PAUSED = "paused"
    const val DONE = "done"
    /** The same end, give or take the network's time, is the same end. */
    private const val SAME_MS = 1_500L

    private fun number(o: JsonObject, key: String) = runCatching { o[key]?.jsonPrimitive?.doubleOrNull }.getOrNull()
    private fun words(o: JsonObject, key: String) =
        runCatching { o[key]?.jsonPrimitive?.contentOrNull }.getOrNull().orEmpty().trim().take(80)
    private fun yes(o: JsonObject, key: String) = o.bool(key) == true

    /** The server's `{timers, now}`, with its time; null for an answer without them (an older server). */
    fun parse(answer: JsonObject?, received: Long, length: (Int) -> String): Pair<List<PhoneTimer>, Double>? {
        val rows = answer?.get("timers") as? JsonArray ?: return null
        val now = number(answer, "now") ?: return null
        return rows.mapNotNull { row ->
            val o = runCatching { row.jsonObject }.getOrNull() ?: return@mapNotNull null
            val id = words(o, "id").ifEmpty { return@mapNotNull null }
            val state = words(o, "state").takeIf { it == RUNNING || it == PAUSED || it == DONE } ?: return@mapNotNull null
            val ends = number(o, "ends_at")
            if (state == RUNNING && ends == null) return@mapNotNull null
            val what = words(o, "label").ifEmpty { length(number(o, "seconds")?.toInt() ?: 0) }
            val recipe = words(o, "recipe")
            PhoneTimer(id, if (recipe.isEmpty()) what else "$what · $recipe", state,
                if (state == RUNNING) received + ((ends!! - now) * 1000).roundToLong() else 0L,
                number(o, "remaining")?.toInt() ?: 0, yes(o, "mine"), yes(o, "add"), yes(o, "pause"), yes(o, "stop"))
        } to now
    }

    fun stored(text: String): List<PhoneTimer> = (runCatching { json.parseToJsonElement(text) }.getOrNull() as? JsonArray).orEmpty().mapNotNull {
        val o = runCatching { it.jsonObject }.getOrNull() ?: return@mapNotNull null
        PhoneTimer(o.str("id") ?: return@mapNotNull null, o.str("title").orEmpty(), o.str("state").orEmpty(),
            number(o, "ends_at")?.toLong() ?: 0L, number(o, "remaining")?.toInt() ?: 0,
            yes(o, "mine"), yes(o, "add"), yes(o, "pause"), yes(o, "stop"))
    }

    fun store(timers: List<PhoneTimer>): String = buildJsonArray { timers.forEach { add(it.json()) } }.toString()

    fun wanted(timers: List<PhoneTimer>, show: String): List<PhoneTimer> = when (show) {
        ALL -> timers
        OFF -> emptyList()
        else -> timers.filter { it.mine }
    }

    /** The new list, each end kept as it was when it is the same one. */
    fun settle(found: List<PhoneTimer>, before: List<PhoneTimer>): List<PhoneTimer> = found.map { t ->
        val was = before.firstOrNull { it.id == t.id }
        if (was != null && was.state == RUNNING && t.state == RUNNING && abs(was.endsAt - t.endsAt) < SAME_MS) t.copy(endsAt = was.endsAt) else t
    }

    enum class Ring { NO, SURE, UNSURE }

    /**
     * Its time came on this phone ([was], as last known). [heard]: the house's list just now, or
     * null when it did not answer. SURE: the house says it went off. UNSURE: it may have been
     * stopped there, and the notification says so. NO: it was stopped, paused or made longer.
     */
    fun ring(was: PhoneTimer, heard: List<PhoneTimer>?, now: Long): Ring {
        if (heard == null) return Ring.UNSURE
        val t = heard.firstOrNull { it.id == was.id }
            // Home Assistant's are simply gone once they end, as they are once stopped.
            ?: return if (was.id.startsWith("timer.")) Ring.UNSURE else Ring.NO
        return when {
            t.state == DONE -> Ring.SURE
            // The house is a moment behind this phone.
            t.state == RUNNING && t.endsAt - now < SAME_MS * 2 -> Ring.SURE
            else -> Ring.NO
        }
    }
}

/** The Android half: a quiet countdown for each timer, and one notification when it ends. */
object PhoneTimers {
    private const val TAG = "HfTimers"
    /** The countdown: quiet, and what Android 16 may show as a Live Update. */
    private const val CHANNEL = "timers"
    private const val CHANNEL_DONE = "timers_done"
    private const val COUNTING = "timer"
    private const val OVER = "timer-done"
    /** At the end the house gets this long to say whether it was stopped. */
    private const val ASK_MS = 4_000L
    /** A countdown Android never let end goes by itself. */
    private const val STALE_MS = 2 * 3600_000L
    /** `Notification.EXTRA_REQUEST_PROMOTED_ONGOING` (Android 16): without meaning before it. */
    private const val PROMOTE = "android.requestPromotedOngoing"

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var stamp = 0.0
    private val drawn = HashMap<String, String>()
    private val problems = HashMap<String, String>()
    private val listeners = HashMap<String, AlarmManager.OnAlarmListener>()

    private fun nm(ctx: Context) = ctx.getSystemService(NotificationManager::class.java)

    private fun length(seconds: Int): String {
        val form = android.icu.text.MeasureFormat.getInstance(java.util.Locale.getDefault(), android.icu.text.MeasureFormat.FormatWidth.SHORT)
        fun of(n: Int, unit: android.icu.util.MeasureUnit) = android.icu.util.Measure(n, unit)
        val parts = listOf(of(seconds / 3600, android.icu.util.MeasureUnit.HOUR), of(seconds / 60 % 60, android.icu.util.MeasureUnit.MINUTE),
            of(seconds % 60, android.icu.util.MeasureUnit.SECOND)).filter { it.number.toInt() > 0 }
        return form.formatMeasures(*parts.ifEmpty { listOf(of(0, android.icu.util.MeasureUnit.SECOND)) }.toTypedArray())
    }

    /** Ask the house now. True when it answered. */
    suspend fun refresh(ctx: Context): Boolean {
        val (code, said) = Personal.client().timers()
        return code == 200 && take(ctx, said)
    }

    /** The timers of an answer; one made before the last is dropped. */
    @Synchronized fun take(ctx: Context, answer: JsonObject?): Boolean {
        val (found, made) = TimerPolicy.parse(answer, System.currentTimeMillis(), ::length) ?: return false
        // A minute back is a slower answer; more, and the house's clock was set.
        if (made < stamp && stamp - made <= 60) return true
        stamp = made
        val before = TimerPolicy.stored(Prefs.timers)
        val timers = TimerPolicy.settle(found, before)
        Prefs.timers = TimerPolicy.store(timers)
        problems.keys.retainAll(timers.map { it.id }.toSet())
        // It went off at home and Android has not let this phone's alarm come yet.
        val late = timers.filter { t -> t.state == TimerPolicy.DONE && before.any { it.id == t.id && it.state == TimerPolicy.RUNNING } }
        apply(ctx)
        TimerPolicy.wanted(late, Prefs.timerShow).forEach { ring(ctx, it, sure = true) }
        return true
    }

    /** What the phone shows follows the list kept. */
    @Synchronized fun apply(ctx: Context) {
        val nm = nm(ctx) ?: return
        val now = System.currentTimeMillis()
        val timers = TimerPolicy.wanted(TimerPolicy.stored(Prefs.timers), Prefs.timerShow)
        val live = timers.filter { it.state == TimerPolicy.PAUSED || it.state == TimerPolicy.RUNNING }
        val ids = live.map { it.id }.toSet()
        Prefs.timersDismissed = Prefs.timersDismissed intersect ids
        // One that runs again (a minute more) may ring again.
        Prefs.timersRung = Prefs.timersRung.filter { id -> timers.any { it.id == id && !(it.state == TimerPolicy.RUNNING && it.endsAt > now) } }.toSet()
        val shown = nm.activeNotifications.filter { it.tag == COUNTING || it.tag == OVER }
        for (n in shown) {
            val keep = if (n.tag == COUNTING) live.any { it.id.hashCode() == n.id }
                else timers.any { it.id.hashCode() == n.id && (it.state == TimerPolicy.DONE || it.id in Prefs.timersRung) }
            if (!keep) nm.cancel(n.tag, n.id)
        }
        (Prefs.timerAlarms - live.filter { it.state == TimerPolicy.RUNNING }.map { it.id }.toSet()).forEach { unset(ctx, it) }
        drawn.keys.retainAll(ids)
        for (t in live) {
            if (t.state == TimerPolicy.RUNNING && t.id !in Prefs.timersRung) set(ctx, t)
            if (t.id in Prefs.timersDismissed || t.id in Prefs.timersRung || !Personal.mayNotify(ctx)) continue
            val face = t.toString() + problems[t.id].orEmpty()
            if (drawn[t.id] == face && shown.any { it.tag == COUNTING && it.id == t.id.hashCode() }) continue
            drawn[t.id] = face
            nm.notify(COUNTING, t.id.hashCode(), counting(ctx, t, now))
        }
    }

    private fun channels(ctx: Context) {
        nm(ctx)?.createNotificationChannels(listOf(
            NotificationChannel(CHANNEL, ctx.getString(R.string.timers_title), NotificationManager.IMPORTANCE_LOW).apply {
                description = ctx.getString(R.string.timers_channel); setShowBadge(false)
            },
            NotificationChannel(CHANNEL_DONE, ctx.getString(R.string.timers_channel_done_title), NotificationManager.IMPORTANCE_HIGH).apply {
                description = ctx.getString(R.string.timers_channel_done)
            }))
    }

    private fun intent(ctx: Context, action: String, id: String) =
        Intent(ctx, TimerReceiver::class.java).setAction(action).setData(Uri.fromParts("homeframe-timer", id, null)).addFlags(Intent.FLAG_RECEIVER_FOREGROUND)

    private fun pending(ctx: Context, action: String, id: String): PendingIntent =
        PendingIntent.getBroadcast(ctx, 0, intent(ctx, action, id), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    private fun action(ctx: Context, name: Int, action: String, t: PhoneTimer) =
        Notification.Action.Builder(Icon.createWithResource(ctx, R.drawable.ic_notification), ctx.getString(name), pending(ctx, action, t.id)).build()

    private fun open(ctx: Context): PendingIntent = PendingIntent.getActivity(ctx, 3,
        Intent(ctx, PersonalActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    private fun counting(ctx: Context, t: PhoneTimer, now: Long): Notification {
        channels(ctx)
        val running = t.state == TimerPolicy.RUNNING
        val b = Notification.Builder(ctx, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(t.title)
            .setContentText(problems[t.id] ?: if (running) ctx.getString(R.string.timers_ends, DateFormat.getTimeFormat(ctx).format(t.endsAt))
                else ctx.getString(R.string.timers_paused, DateUtils.formatElapsedTime(t.remaining.toLong())))
            .setCategory("stopwatch")
            .setOngoing(true).setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setContentIntent(open(ctx))
            .setDeleteIntent(pending(ctx, TimerReceiver.DISMISSED, t.id))
        if (running) b.setWhen(t.endsAt).setShowWhen(true).setUsesChronometer(true).setChronometerCountDown(true)
            .setTimeoutAfter(t.endsAt - now + STALE_MS) else b.setShowWhen(false)
        if (t.add) b.addAction(action(ctx, R.string.timers_add, TimerReceiver.ADD, t))
        if (t.pause) b.addAction(if (running) action(ctx, R.string.timers_pause, TimerReceiver.PAUSE, t) else action(ctx, R.string.timers_resume, TimerReceiver.RESUME, t))
        if (t.stop) b.addAction(action(ctx, R.string.timers_stop, TimerReceiver.CANCEL, t))
        // A Live Update (Android 16) is for what its person started; the house's others stay an ordinary one.
        if (t.mine) b.addExtras(Bundle().apply { putBoolean(PROMOTE, true) })
        return b.build()
    }

    /** Once, with one sound: [sure] when the house says it went off. */
    @Synchronized private fun ring(ctx: Context, t: PhoneTimer, sure: Boolean) {
        if (t.id in Prefs.timersRung) return
        Prefs.timersRung = Prefs.timersRung + t.id
        unset(ctx, t.id)
        val nm = nm(ctx) ?: return
        nm.cancel(COUNTING, t.id.hashCode())
        drawn.remove(t.id)
        if (!Personal.mayNotify(ctx)) return
        channels(ctx)
        val words = ctx.getString(if (sure) R.string.timers_done_sure else R.string.timers_done_unsure)
        nm.notify(OVER, t.id.hashCode(), Notification.Builder(ctx, CHANNEL_DONE)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(ctx.getString(R.string.timers_done, t.title))
            .setContentText(words).setStyle(Notification.BigTextStyle().bigText(words))
            .setCategory(Notification.CATEGORY_ALARM)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setContentIntent(open(ctx)).setAutoCancel(true)
            .addAction(action(ctx, R.string.timers_done_stop, TimerReceiver.CANCEL, t))
            .build())
        Log.i(TAG, "a timer ended (${if (sure) "the house says so" else "the house was not heard"})")
    }

    fun exact(ctx: Context): Boolean = AlarmScheduler.exactAllowed(ctx)

    /**
     * Its end. Exact where Android lets this app ("Alarms & reminders"; the app's own build has
     * it, the Play build's person allows it in Settings). Else Android may wait up to an hour,
     * more in Doze; while the app still runs, a listener alarm, which needs no permission, is exact.
     */
    @SuppressLint("MissingPermission", "ScheduleExactAlarm")
    private fun set(ctx: Context, t: PhoneTimer) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val op = pending(ctx, TimerReceiver.RING, t.id)
        Prefs.timerAlarms = Prefs.timerAlarms + t.id
        val exact = exact(ctx) && runCatching { am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, t.endsAt, op) }.isSuccess
        listeners.remove(t.id)?.let { am.cancel(it) }
        if (exact) return
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, t.endsAt, op)
        val listener = AlarmManager.OnAlarmListener { scope.launch { over(ctx.applicationContext, t.id) } }
        runCatching { am.setExact(AlarmManager.RTC_WAKEUP, t.endsAt, TAG, listener, Handler(Looper.getMainLooper())) }
            .onSuccess { listeners[t.id] = listener }
    }

    private fun unset(ctx: Context, id: String) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        am.cancel(pending(ctx, TimerReceiver.RING, id))
        listeners.remove(id)?.let { am.cancel(it) }
        Prefs.timerAlarms = Prefs.timerAlarms - id
    }

    /** Its time has come: the house is asked first, so one stopped there stays quiet. */
    suspend fun over(ctx: Context, id: String) {
        Prefs.init(ctx)
        val was = TimerPolicy.wanted(TimerPolicy.stored(Prefs.timers), Prefs.timerShow).firstOrNull { it.id == id && it.state == TimerPolicy.RUNNING } ?: return
        // The call itself can't be cut short, so it is left behind and its answer taken when it comes.
        val asking = scope.async { refresh(ctx) }
        val heard = if (withTimeoutOrNull(ASK_MS) { asking.await() } == true) TimerPolicy.stored(Prefs.timers) else null
        val ring = TimerPolicy.ring(was, heard, System.currentTimeMillis())
        if (ring != TimerPolicy.Ring.NO) ring(ctx, was, sure = ring == TimerPolicy.Ring.SURE)
    }

    /** A button on a notification. */
    suspend fun press(ctx: Context, id: String, action: String) {
        val (code, said) = Personal.client().pressTimer(id, action)
        when (code) {
            200 -> { synchronized(this) { problems.remove(id) }; take(ctx, said) }
            404 -> refresh(ctx)
            else -> {
                synchronized(this) { problems[id] = said?.str("detail")?.take(120) ?: ctx.getString(R.string.timers_away) }
                apply(ctx)
            }
        }
        // One that had gone off: its notification has done its work.
        if (action == "cancel" && code == 200) nm(ctx)?.cancel(OVER, id.hashCode())
    }

    fun dismissed(id: String) { Prefs.timersDismissed = Prefs.timersDismissed + id }

    /** After a restart or an update of the app, whose alarms and notifications Android forgot. */
    fun restore(ctx: Context) {
        if (Prefs.timers.isEmpty()) return
        apply(ctx)
    }

    fun choose(ctx: Context, show: String) {
        Prefs.timerShow = show
        // Turned on again: one swiped away before may come back.
        Prefs.timersDismissed = emptySet()
        apply(ctx)
        scope.launch { refresh(ctx.applicationContext) }
    }

    /** Somebody started a timer here, and Android has not been asked yet whether it may notify. */
    fun shouldAsk(ctx: Context): Boolean = Build.VERSION.SDK_INT >= 33 && !Personal.mayNotify(ctx) && !Prefs.timersAsked &&
        Prefs.timerShow != TimerPolicy.OFF && TimerPolicy.stored(Prefs.timers).any { it.mine && it.state == TimerPolicy.RUNNING }

    /** The board is on the glass: every notification of the app's goes but the countdowns. */
    fun cancelOthers(ctx: Context) {
        val nm = nm(ctx) ?: return
        nm.activeNotifications.filter { it.tag != COUNTING }.forEach { nm.cancel(it.tag, it.id) }
    }

    /** Unpaired, or a room's screen now: nothing of them is left. */
    @Synchronized fun forget(ctx: Context) {
        Prefs.timers = ""
        apply(ctx)
        Prefs.timerShow = TimerPolicy.MINE; Prefs.timersAsked = false
        stamp = 0.0
    }
}

/** A timer's alarm, and the buttons on its notifications. Inside the app only. */
class TimerReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val id = intent.data?.schemeSpecificPart?.takeIf { it.isNotEmpty() } ?: return
        Prefs.init(ctx)
        if (!Prefs.provisioned || Prefs.use != UsePolicy.PERSONAL) return
        if (intent.action == DISMISSED) { PhoneTimers.dismissed(id); return }
        val app = ctx.applicationContext
        val done = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                when (intent.action) {
                    RING -> PhoneTimers.over(app, id)
                    ADD, PAUSE, RESUME, CANCEL -> PhoneTimers.press(app, id, intent.action!!)
                }
            } finally {
                done.finish()
            }
        }
    }

    companion object {
        const val RING = "ring"
        const val DISMISSED = "dismissed"
        const val ADD = "add"
        const val PAUSE = "pause"
        const val RESUME = "resume"
        const val CANCEL = "cancel"
    }
}

/** The settings' section: which timers, what it can't know, and on-time alerts where Android asks for them. */
internal fun PersonalSettingsActivity.timersSection(box: android.widget.LinearLayout) {
    box.addView(heading(getString(R.string.timers_title)))
    val choices = listOf(TimerPolicy.OFF to R.string.timers_show_off, TimerPolicy.MINE to R.string.timers_show_mine, TimerPolicy.ALL to R.string.timers_show_all)
    val at = choices.indexOfFirst { it.first == Prefs.timerShow }.coerceAtLeast(0)
    box.addView(text(getString(choices[at].second), 15f, PersonalActivity.TEXT))
    box.addView(text(getString(R.string.timers_how), 15f))
    box.addView(text(getString(R.string.timers_limit), 15f))
    box.addView(button(getString(R.string.timers_choose)) {
        AlertDialog.Builder(this).setTitle(R.string.timers_choose)
            .setSingleChoiceItems(choices.map { getString(it.second) }.toTypedArray(), at) { dialog, i ->
                dialog.dismiss()
                PhoneTimers.choose(applicationContext, choices[i].first)
                if (Build.VERSION.SDK_INT >= 33 && choices[i].first != TimerPolicy.OFF && !Personal.mayNotify(this)) {
                    requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 0)
                }
                refresh()
            }
            .setNegativeButton(android.R.string.cancel, null).show()
    })
    if (Build.VERSION.SDK_INT >= 31 && Prefs.timerShow != TimerPolicy.OFF && !PhoneTimers.exact(this)) {
        box.addView(text(getString(R.string.timers_late), 15f))
        box.addView(button(getString(R.string.timers_on_time)) {
            runCatching { startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.fromParts("package", packageName, null))) }
        })
    }
}
