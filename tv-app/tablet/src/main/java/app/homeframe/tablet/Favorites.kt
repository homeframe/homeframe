package app.homeframe.tablet

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.PendingIntent
import android.app.StatusBarManager
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ShortcutInfo
import android.content.pm.ShortcutManager
import android.graphics.drawable.Icon
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.util.Log
import android.view.View
import android.view.WindowManager
import android.widget.RemoteViews
import android.widget.Toast
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * The person's favorites outside the app (#400, docs/TABLET-APP.md "Your favorites outside
 * the app"): a home screen widget, three quick-settings tiles and launcher shortcuts. Which
 * favorites leave the app is the server's to say (backend panels/favorites.py), and it
 * decides again at every press; this app only shows what it was given. Nothing pressed here
 * is queued: a light that turns on an hour later, when the phone is back, is nobody's wish.
 */
object Favorites {
    private const val TAG = "HfFavorites"
    /** Three tiles opened at once ask once. */
    private const val FRESH_MS = 3_000L
    private val asking = Mutex()
    @Volatile private var askedAt = 0L

    /** What a press came to. */
    sealed interface Pressed {
        data class Done(val item: FavoriteItem) : Pressed
        data class Failed(val words: String) : Pressed
    }

    fun list(): List<FavoriteItem> = Prefs.favorites.takeIf { it.isNotEmpty() }
        ?.let { runCatching { FavoriteItem.parseAll(json.parseToJsonElement(it)) }.getOrNull() }.orEmpty()

    /** The poll's, or an answer to [refresh]. */
    fun take(ctx: Context, answer: kotlinx.serialization.json.JsonObject) {
        val said = FavoriteItem.parseAll(answer["favorites"]) ?: return
        FavoritesWidget.said = ""
        keep(ctx, said)
    }

    private fun keep(ctx: Context, items: List<FavoriteItem>) {
        Prefs.favorites = FavoriteItem.writeAll(items)
        FavoritesWidget.update(ctx)
        shortcuts(ctx)
    }

    /** Unpaired, or a room's screen now: nothing of the person's stays outside. */
    fun clear(ctx: Context) {
        Prefs.favorites = ""
        for (slot in FavoriteTile.SLOTS) Prefs.setFavoriteTile(slot, "")
        FavoritesWidget.said = ""
        FavoritesWidget.update(ctx)
        shortcuts(ctx)
    }

    /** Ask the server how they are now; what was known stays when it does not answer. */
    suspend fun refresh(ctx: Context) = asking.withLock {
        if (!Quick.usable(ctx) || SystemClock.elapsedRealtime() - askedAt < FRESH_MS) return@withLock
        val answer = withContext(Dispatchers.IO) { Personal.client().personal(listOf("favorites")) } ?: return@withLock
        askedAt = SystemClock.elapsedRealtime()
        take(ctx, answer)
    }

    suspend fun press(ctx: Context, id: String, asked: FavoriteAction): Pressed {
        if (!Quick.usable(ctx)) return Pressed.Failed(ctx.getString(R.string.tile_personal_only))
        var action = asked
        if (action == FavoriteAction.TOGGLE) {
            refresh(ctx)
            action = list().firstOrNull { it.id == id }?.tap ?: return Pressed.Failed(ctx.getString(R.string.favorite_gone))
        }
        for (base in ServerChoice.order(Prefs.serverUrl, Prefs.publicUrl, Prefs.activeUrl, recheckLan = false)) {
            val (status, answer) = Personal.clientFor(base).pressFavorite(id, action)
            if (status == null) continue
            Prefs.activeUrl = base
            val item = FavoriteItem.from(answer?.get("favorite"))
            if (status !in 200..299 || item == null) {
                return Pressed.Failed(Outbox.detail(answer) ?: ctx.getString(R.string.tile_failed))
            }
            keep(ctx, list().map { if (it.id == id) item else it })
            return Pressed.Done(item)
        }
        return Pressed.Failed(ctx.getString(R.string.tile_away))
    }

    /** "On", "Closed", "Playing"; for one that runs, what a tap does. */
    fun words(ctx: Context, item: FavoriteItem): String = ctx.getString(when {
        !item.available -> R.string.favorite_unavailable
        item.runs -> R.string.favorite_run
        item.domain == "cover" -> if (item.on) R.string.favorite_open else R.string.favorite_closed
        item.domain == "media_player" -> if (item.on) R.string.favorite_playing else R.string.favorite_paused
        else -> if (item.on) R.string.favorite_on else R.string.favorite_off
    })

    /** What is said after a press: "Kitchen: On", "Ran Movie night". */
    fun doneWords(ctx: Context, item: FavoriteItem): String =
        if (item.runs) ctx.getString(R.string.favorite_ran, item.name) else ctx.getString(R.string.favorite_is, item.name, words(ctx, item))

    fun icon(item: FavoriteItem): Int = when (item.domain) {
        "light" -> R.drawable.ic_fav_light
        "fan" -> R.drawable.ic_fav_fan
        "cover" -> R.drawable.ic_fav_cover
        "media_player" -> R.drawable.ic_fav_media
        "scene", "script" -> R.drawable.ic_fav_scene
        else -> R.drawable.ic_fav_power
    }

    // --- launcher shortcuts ----------------------------------------------------------

    private fun info(ctx: Context, item: FavoriteItem, rank: Int = 0): ShortcutInfo =
        ShortcutInfo.Builder(ctx, FavoriteShortcut.id(item.id))
            .setShortLabel(item.name)
            .setIcon(Icon.createWithResource(ctx, R.drawable.ic_shortcut_favorite))
            .setRank(rank)
            .setDisabledMessage(ctx.getString(R.string.favorite_gone))
            .setIntent(Intent(ctx, FavoriteActivity::class.java).setAction(Intent.ACTION_VIEW).putExtra(FavoriteActivity.ID, item.id))
            .build()

    /**
     * The first two on the icon's long press; the ones put on the home screen by hand
     * renamed with their favorite, and grayed out when it may not be used outside anymore.
     */
    fun shortcuts(ctx: Context) {
        runCatching {
            val sm = ctx.getSystemService(ShortcutManager::class.java) ?: return
            val items = if (Quick.usable(ctx)) list() else emptyList()
            val pinned = sm.pinnedShortcuts.mapNotNull { s -> FavoriteShortcut.entity(s.id)?.let { it to s } }
            val (kept, gone) = pinned.partition { (entity, _) -> items.any { it.id == entity } }
            gone.filter { it.second.isEnabled }.map { it.second.id }.takeIf { it.isNotEmpty() }
                ?.let { sm.disableShortcuts(it, ctx.getString(R.string.favorite_gone)) }
            kept.filter { !it.second.isEnabled }.map { it.second.id }.takeIf { it.isNotEmpty() }?.let { sm.enableShortcuts(it) }
            kept.mapNotNull { (entity, s) -> items.first { it.id == entity }.takeIf { it.name != s.shortLabel?.toString() } }
                .takeIf { it.isNotEmpty() }?.let { renamed -> sm.updateShortcuts(renamed.map { info(ctx, it) }) }
            val room = (sm.maxShortcutCountPerActivity - sm.manifestShortcuts.size).coerceIn(0, FavoriteShortcut.ON_ICON)
            val wanted = items.take(room).mapIndexed { i, item -> info(ctx, item, i) }
            // Android counts how often a closed app sets these: only when they changed.
            fun said(all: List<ShortcutInfo>) = all.sortedBy { it.rank }.map { it.id to it.shortLabel?.toString() }
            if (said(wanted) != said(sm.dynamicShortcuts)) sm.dynamicShortcuts = wanted
        }.onFailure { Log.w(TAG, "shortcuts not changed (${it.javaClass.simpleName})") }
    }

    /** Ask the launcher to put a favorite on the home screen; false when it cannot. */
    fun pin(ctx: Context, item: FavoriteItem): Boolean = Quick.canPin(ctx) && runCatching {
        ctx.getSystemService(ShortcutManager::class.java)?.requestPinShortcut(info(ctx, item), null) == true
    }.getOrDefault(false)
}

/**
 * A favorite's launcher shortcut: presses it and says what came of it, with nothing to see.
 * Not exported: only this app's own shortcuts open it, so no other app can press one.
 */
class FavoriteActivity : Activity() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Prefs.init(this)
        val id = intent.getStringExtra(ID)
        // Drawn again (the phone was turned): pressed already.
        if (id == null || savedInstanceState != null) { finish(); return }
        // Nothing here to touch: what is under it stays usable.
        window.addFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE)
        scope.launch {
            val words = when (val pressed = Favorites.press(applicationContext, id, FavoriteAction.TOGGLE)) {
                is Favorites.Pressed.Done -> Favorites.doneWords(this@FavoriteActivity, pressed.item)
                is Favorites.Pressed.Failed -> pressed.words
            }
            Toast.makeText(applicationContext, words, Toast.LENGTH_SHORT).show()
            finish()
        }
    }

    override fun onDestroy() { scope.cancel(); super.onDestroy() }

    companion object { const val ID = "favorite" }
}

/** The favorites widget: each a button that is lit while it is on, as many as fit. */
class FavoritesWidget : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, manager: AppWidgetManager, ids: IntArray) {
        Prefs.init(ctx)
        ids.forEach { manager.updateAppWidget(it, views(ctx, manager, it)) }
        // Placed just now: the next poll brings how they are.
        if (Quick.usable(ctx)) PersonalJob.followUp(ctx, soon = true)
    }

    override fun onAppWidgetOptionsChanged(ctx: Context, manager: AppWidgetManager, id: Int, options: Bundle) {
        Prefs.init(ctx)
        manager.updateAppWidget(id, views(ctx, manager, id))
    }

    override fun onReceive(ctx: Context, intent: Intent) {
        if (intent.action != PRESS) { super.onReceive(ctx, intent); return }
        Prefs.init(ctx)
        val id = intent.getStringExtra(FavoriteActivity.ID) ?: return
        val action = FavoriteAction.of(intent.getStringExtra(ACTION))
        val app = ctx.applicationContext
        val waiting = goAsync()
        Quick.scope.launch {
            try {
                said = app.getString(R.string.favorite_sending)
                update(app)
                // Of its own, so a server that hangs cannot hold the broadcast past its time.
                val press = Quick.scope.async { Favorites.press(app, id, action) }
                val pressed = withTimeoutOrNull(WAIT_MS) { press.await() }
                said = when (pressed) {
                    is Favorites.Pressed.Done -> if (pressed.item.runs) Favorites.doneWords(app, pressed.item) else ""
                    is Favorites.Pressed.Failed -> pressed.words
                    null -> app.getString(R.string.tile_away)
                }
                update(app)
            } finally { waiting.finish() }
        }
    }

    companion object {
        private const val PRESS = "app.homeframe.tablet.FAVORITE_PRESS"
        private const val ACTION = "action"
        /** Android gives a broadcast about a minute; the person gives it less. */
        private const val WAIT_MS = 25_000L

        /** The line under the buttons: what a press came to, until the next look at the server. */
        @Volatile var said = ""

        fun update(ctx: Context) {
            val manager = AppWidgetManager.getInstance(ctx) ?: return
            val ids = manager.getAppWidgetIds(ComponentName(ctx, FavoritesWidget::class.java))
            if (ids.isEmpty()) return
            Prefs.init(ctx)
            ids.forEach { manager.updateAppWidget(it, views(ctx, manager, it)) }
        }

        private fun views(ctx: Context, manager: AppWidgetManager, widgetId: Int): RemoteViews {
            val v = RemoteViews(ctx.packageName, R.layout.widget_favorites)
            val personal = Quick.usable(ctx)
            val items = if (personal) Favorites.list() else emptyList()
            v.setViewVisibility(R.id.favorites_empty, if (items.isEmpty()) View.VISIBLE else View.GONE)
            v.setTextViewText(R.id.favorites_empty, ctx.getString(if (personal) R.string.favorites_widget_none else R.string.widget_setup))
            v.setViewVisibility(R.id.favorites_said, if (said.isEmpty() || items.isEmpty()) View.GONE else View.VISIBLE)
            v.setTextViewText(R.id.favorites_said, said)
            // The smaller of the two sizes the launcher has for it: it fits either way up.
            val size = manager.getAppWidgetOptions(widgetId)
            val grid = FavoritesGrid.of(size.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH) - 12,
                size.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT) - 12, ctx.resources.configuration.fontScale, items.size)
            v.removeAllViews(R.id.favorites_rows)
            if (items.isNotEmpty()) for (r in 0 until grid.rows) {
                val row = RemoteViews(ctx.packageName, R.layout.widget_favorites_row)
                for (c in 0 until grid.columns) row.addView(R.id.favorites_row, cell(ctx, items.getOrNull(r * grid.columns + c)))
                v.addView(R.id.favorites_rows, row)
            }
            v.setOnClickPendingIntent(R.id.favorites_root, PendingIntent.getActivity(ctx, 30,
                Intent(ctx, if (personal) PersonalActivity::class.java else KioskActivity::class.java),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            return v
        }

        private fun cell(ctx: Context, item: FavoriteItem?): RemoteViews {
            val v = RemoteViews(ctx.packageName, R.layout.widget_favorite)
            // An empty place keeps the others their size.
            if (item == null) { v.setViewVisibility(R.id.favorite, View.INVISIBLE); return v }
            val lit = item.on && item.available
            val color = ctx.getColor(if (!item.available) R.color.hf_dim else if (lit) R.color.hf_on_accent else R.color.hf_ink)
            v.setInt(R.id.favorite, "setBackgroundResource", if (lit) R.drawable.widget_favorite_on else R.drawable.widget_favorite_off)
            v.setImageViewResource(R.id.favorite_icon, Favorites.icon(item))
            v.setInt(R.id.favorite_icon, "setColorFilter", color)
            v.setTextViewText(R.id.favorite_name, item.name)
            v.setTextColor(R.id.favorite_name, color)
            v.setContentDescription(R.id.favorite, ctx.getString(R.string.favorite_is, item.name, Favorites.words(ctx, item)))
            if (item.available) v.setOnClickPendingIntent(R.id.favorite, PendingIntent.getBroadcast(ctx, 31,
                // Each favorite and way is an intent of its own: its address tells them apart.
                Intent(ctx, FavoritesWidget::class.java).setAction(PRESS)
                    .setData(Uri.Builder().scheme("homeframe-favorite").authority("press").appendPath(item.id).appendPath(item.tap.wire).build())
                    .putExtra(FavoriteActivity.ID, item.id).putExtra(ACTION, item.tap.wire),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            return v
        }
    }
}

/**
 * A quick-settings tile for one favorite, chosen in the app's settings. Android has a tile
 * only for each service an app declares, so there are three. It works on a locked phone, as
 * the scene tile does: what could open the house is never offered to it.
 */
abstract class FavoriteTile(private val slot: Int) : TileService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private fun item(): FavoriteItem? = Prefs.favoriteTile(slot).takeIf { it.isNotEmpty() && Quick.usable(this) }
        ?.let { id -> Favorites.list().firstOrNull { it.id == id } }

    override fun onStartListening() {
        super.onStartListening()
        Prefs.init(this)
        paint()
        if (item() != null) scope.launch { Favorites.refresh(applicationContext); paint() }
    }

    override fun onDestroy() { scope.cancel(); super.onDestroy() }

    private fun paint(said: String? = null) {
        val tile = qsTile ?: return
        val usable = Quick.usable(this)
        val item = item()
        tile.label = item?.name ?: getString(R.string.favorite_tile, slot)
        tile.icon = Icon.createWithResource(this, item?.let { Favorites.icon(it) } ?: R.drawable.ic_fav_star)
        tile.state = when {
            !usable || item?.available == false -> Tile.STATE_UNAVAILABLE
            item?.on == true -> Tile.STATE_ACTIVE
            else -> Tile.STATE_INACTIVE
        }
        if (Build.VERSION.SDK_INT >= 29) tile.subtitle = said ?: when {
            !usable -> getString(R.string.tile_personal_only)
            item == null -> getString(R.string.tile_choose)
            else -> Favorites.words(this, item)
        }
        tile.updateTile()
    }

    override fun onClick() {
        super.onClick()
        Prefs.init(this)
        if (!Quick.usable(this)) return
        val item = item()
        if (item == null) { openSettings(); return }
        paint(getString(R.string.favorite_sending))
        val app = applicationContext
        // Sent even if the shade is closed at once; only the painting stops with the tile.
        val sent = Quick.scope.launch {
            val pressed = Favorites.press(app, item.id, FavoriteAction.TOGGLE)
            scope.launch {
                paint(when (pressed) {
                    is Favorites.Pressed.Done -> if (pressed.item.runs) getString(R.string.tile_done) else null
                    is Favorites.Pressed.Failed -> pressed.words.take(40)
                })
            }
        }
        sent.invokeOnCompletion { it?.let { e -> Log.w("HfFavorites", "tile: ${e.javaClass.simpleName}") } }
    }

    @SuppressLint("StartActivityAndCollapseDeprecated")
    private fun openSettings() {
        val intent = Intent(this, PersonalSettingsActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 32, intent, PendingIntent.FLAG_IMMUTABLE))
        } else {
            @Suppress("DEPRECATION") startActivityAndCollapse(intent)
        }
    }

    companion object {
        val SLOTS = 1..3
        private fun service(slot: Int) = when (slot) {
            1 -> FavoriteTile1::class.java
            2 -> FavoriteTile2::class.java
            else -> FavoriteTile3::class.java
        }

        /** Android 13 and later can offer to add the tile itself; before that the person drags it in. */
        fun offer(activity: Activity, slot: Int, item: FavoriteItem) {
            if (Build.VERSION.SDK_INT < 33) return
            runCatching {
                activity.getSystemService(StatusBarManager::class.java)?.requestAddTileService(
                    ComponentName(activity, service(slot)), item.name,
                    Icon.createWithResource(activity, Favorites.icon(item)), activity.mainExecutor) { }
            }
        }
    }
}

class FavoriteTile1 : FavoriteTile(1)
class FavoriteTile2 : FavoriteTile(2)
class FavoriteTile3 : FavoriteTile(3)

/** The app's settings: what the server lets this person use outside the app, the tiles and the home screen. */
internal fun PersonalSettingsActivity.favoritesSection(box: android.widget.LinearLayout) {
    box.addView(heading(getString(R.string.favorites_title)))
    box.addView(text(getString(R.string.favorites_detail), 15f))
    val items = Favorites.list()
    // So a favorite that is missing outside is seen to be missing here.
    box.addView(text(if (items.isEmpty()) getString(R.string.favorites_none) else items.joinToString(", ") { it.name }, 15f,
        if (items.isEmpty()) PersonalActivity.SUB else PersonalActivity.TEXT))
    if (items.isEmpty()) return
    val names = items.map { it.name }.toTypedArray()
    for (slot in FavoriteTile.SLOTS) {
        val now = items.firstOrNull { it.id == Prefs.favoriteTile(slot) }
        val words = if (now != null) getString(R.string.favorite_tile_is, slot, now.name) else getString(R.string.favorite_tile_choose, slot)
        box.addView(button(words) {
            AlertDialog.Builder(this).setTitle(getString(R.string.favorite_tile, slot))
                .setItems(names) { _, i -> Prefs.setFavoriteTile(slot, items[i].id); FavoriteTile.offer(this, slot, items[i]); refresh() }
                .setNegativeButton(android.R.string.cancel, null)
                .apply { if (now != null) setNeutralButton(R.string.favorite_tile_clear) { _, _ -> Prefs.setFavoriteTile(slot, ""); refresh() } }
                .show()
        })
    }
    if (Quick.canPin(this)) box.addView(button(getString(R.string.favorite_pin)) {
        AlertDialog.Builder(this).setTitle(R.string.settings_shortcuts_pick)
            .setItems(names) { _, i -> Favorites.pin(this, items[i]) }
            .setNegativeButton(android.R.string.cancel, null).show()
    })
}
