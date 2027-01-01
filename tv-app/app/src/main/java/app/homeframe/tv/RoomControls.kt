package app.homeframe.tv

import android.content.Context
import android.graphics.PixelFormat
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.WindowManager
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.*
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.tv.material3.*
import kotlinx.coroutines.delay

/**
 * Room controls over any app (#398): the remote's room-controls key (RoomControlsConfig.key,
 * caught by KeyService) opens a small panel in the top corner over whatever plays: the room's
 * lights, its scene buttons, its speaker's volume and its thermostat, from the states the TV
 * already watches. One column: Up and Down walk it top to bottom, Left and Right change a level
 * (in reading order: on an Arabic screen Left is up), OK switches, Back or the key again closes.
 *
 * While it is closed there is no window at all, so nothing takes a key or focus from the app in
 * front; while it is open its window takes the D-pad (as the sleep menu's does) and the app
 * underneath keeps playing. It never sends a media key or touches playback. Calls go the way
 * the home screen's own Lights menu and thermostat chip go (HaClient: direct, or through the
 * server's socket, whose checks are the walls'), and only for what this TV's profile may switch.
 *
 * Without "Display over other apps" it never opens (RoomControlsLogic.opens): the key stays the
 * app's, and the admin says what to allow (the TV's `overlay` in its hello).
 */
object RoomControls {
    private val main = Handler(Looper.getMainLooper())
    private var view: ComposeView? = null
    private var owner: OverlayOwner? = null
    private val closeLater = Runnable { view?.let { close(it.context) } }

    /** Closes itself after this long without a key. */
    private const val IDLE_MS = 20_000L

    val isOpen: Boolean get() = view != null

    /** Whether KeyService should take [keyName] for the panel (and leave it out of the app in front). */
    fun wants(ctx: Context, keyName: String): Boolean =
        RoomControlsLogic.opens(Repo.bundle.value.config.room_controls, keyName, OverlayAccess.granted(ctx))

    /**
     * Opened from the app's own context, never the key service's: a window added through an
     * accessibility service's context goes with that service, so the panel vanished whenever the
     * service was rebound (KeyKeeper, a screen reader turned on, uiautomator on the emulator).
     */
    fun toggle(ctx: Context) {
        val app = ctx.applicationContext
        main.post { if (view != null) close(app) else show(app) }
    }

    /** Any key in the panel: it stays open a while longer. */
    private fun touched() { main.removeCallbacks(closeLater); main.postDelayed(closeLater, IDLE_MS) }

    private fun show(ctx: Context) {
        if (!OverlayAccess.granted(ctx)) return
        SleepMenu.close(ctx)                  // one panel at a time
        val wm = ctx.getSystemService(WindowManager::class.java)
        val o = OverlayOwner(); owner = o
        val v = overlayView(ctx, o) { Panel(onKey = ::touched) { close(ctx) } }
        val d = maxOf(ctx.resources.displayMetrics.widthPixels, ctx.resources.displayMetrics.heightPixels) / 1920f
        // focusable while open (flags 0), as the sleep menu: the D-pad is the panel's until it closes
        val lp = WindowManager.LayoutParams(WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, 0, PixelFormat.TRANSLUCENT).apply {
            gravity = windowGravity(ctx, Gravity.TOP or Gravity.END); x = (SAFE_X.value * d).toInt(); y = (SAFE_Y.value * d).toInt()
            title = "Homeframe room controls"
        }
        runCatching { wm.addView(v, lp); view = v }.onFailure { o.destroy(); owner = null }
        if (view != null) touched()
    }

    fun close(ctx: Context) {
        main.removeCallbacks(closeLater)
        view?.let { runCatching { ctx.getSystemService(WindowManager::class.java).removeView(it) } }
        owner?.destroy(); view = null; owner = null
    }
}

private fun ha() = HubService.instance?.ha

@Composable
private fun Panel(onKey: () -> Unit, onClose: () -> Unit) {
    val look = LocalLook.current          // the media look (overlayView)
    val b by Repo.bundle.collectAsState()
    val states by Repo.states.collectAsState()
    val lights = remember(b, states) { roomLights() }
    val rows = remember(b, states, lights) { RoomControlsLogic.rows(b.config, b.access, states, lights) }
    val first = remember { FocusRequester() }
    val room = (b.tv.room.ifBlank { Prefs.room }).replace('_', ' ').replaceFirstChar { it.uppercase() }
    Column(Modifier.width(500.dp).clip(RoundedCornerShape(look.r(20))).background(look.sheet(Color(0xF2141820))).padding(22.dp)
        .onPreviewKeyEvent { e ->
            onKey()
            if (e.type == KeyEventType.KeyUp && (e.key == Key.Back || e.key == Key.Escape)) { onClose(); true } else false
        }) {
        // the heading and the hint start where the rows' words do (a row: 16 dp in, then the dot's 24)
        T(room, 26, look.text, FontWeight.Medium, Modifier.padding(start = 40.dp))
        T(stringResource(R.string.rc_subtitle), 17, look.sub, modifier = Modifier.padding(start = 40.dp, bottom = 10.dp))
        if (rows.isEmpty()) {
            // something to hold focus, so Back still reaches the panel
            ControlRow(stringResource(R.string.rc_nothing), "", look, Modifier.focusRequester(first), maxLines = 3) { onClose() }
        } else Column(Modifier.heightIn(max = 820.dp).verticalScroll(rememberScrollState())) {
            rows.forEachIndexed { i, row ->
                val m = if (i == 0) Modifier.focusRequester(first) else Modifier
                when (row.kind) {
                    RoomControlsLogic.Kind.ALL_LIGHTS -> {
                        val anyOn = lights.any { states[it]?.state == "on" }
                        ControlRow(stringResource(if (anyOn) R.string.lights_all_off else R.string.lights_all_on), "", look, m) {
                            ha()?.callService(if (anyOn) "light.turn_off" else "light.turn_on", mapOf("entity_id" to lights))
                        }
                    }
                    RoomControlsLogic.Kind.LIGHT -> {
                        val s = states[row.id] ?: return@forEachIndexed
                        val on = s.state == "on"
                        val pct = (s.attrs["brightness"] as? Number)?.let { (it.toDouble() / 2.55).toInt() }
                        ControlRow(s.name, when {
                            s.state == "unavailable" -> stringResource(R.string.light_unavailable)
                            on && pct != null -> stringResource(R.string.light_on_percent, pct.toString())
                            on -> stringResource(R.string.light_on)
                            else -> stringResource(R.string.light_off)
                        }, look, m, dot = true, lit = on) { ha()?.callService("light.toggle", mapOf("entity_id" to row.id)) }
                    }
                    RoomControlsLogic.Kind.SCENE -> ControlRow(row.label.ifBlank { row.id.removePrefix("scene:").replace('_', ' ') },
                        stringResource(R.string.rc_scene), look, m) {
                        TvActions.run("button", mapOf("action" to row.id))
                    }
                    RoomControlsLogic.Kind.VOLUME -> {
                        val s = states[row.id] ?: return@forEachIndexed
                        val level = RoomControlsLogic.volume(s) ?: return@forEachIndexed
                        VolumeRow(row.id, RoomControlsLogic.percent(level), stringResource(R.string.rc_volume, s.name.removeSuffix(" Speaker")), look, m)
                    }
                    RoomControlsLogic.Kind.CLIMATE -> {
                        val s = states[row.id] ?: return@forEachIndexed
                        ClimateRow(s, look, m)
                    }
                }
            }
        }
        T(stringResource(if (rows.any { it.kind == RoomControlsLogic.Kind.VOLUME || it.kind == RoomControlsLogic.Kind.CLIMATE })
            R.string.rc_hint_levels else R.string.hint_back_close), 14, look.sub, modifier = Modifier.padding(start = 40.dp, top = 10.dp))
    }
    LaunchedEffect(Unit) { delay(80); runCatching { first.requestFocus() } }
}

@Composable
private fun ControlRow(label: String, value: String, look: Look, modifier: Modifier = Modifier, dot: Boolean = false, lit: Boolean = false,
                       maxLines: Int = 1, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = modifier.fillMaxWidth().padding(vertical = 2.dp).spokenChoice(label, value),
        shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(12.dp)),
        colors = ClickableSurfaceDefaults.colors(containerColor = Color.Transparent, focusedContainerColor = look.ink.copy(alpha = .16f)),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.02f, pressedScale = 1.02f * PRESSED)) {
        Row(Modifier.padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            // every row's words start at the same place; only a light has its dot (on: lamp-lit)
            Box(Modifier.width(24.dp)) {
                if (dot) Box(Modifier.size(10.dp).clip(RoundedCornerShape(50)).background(if (lit) look.lamp else look.ink.copy(alpha = .25f)))
            }
            T(label, 21, look.text, modifier = Modifier.weight(1f), maxLines = maxLines)
            if (value.isNotEmpty()) T(value, 18, look.sub)
        }
    }
}

/**
 * A level that Left and Right change (in reading order, Rtl.readingStep): shown at once, sent
 * once the presses stop, so a held key is one call and not twenty.
 */
@Composable
private fun LevelRow(label: String, value: String, look: Look, modifier: Modifier, onStep: (Int) -> Unit) {
    val rtl = isRtl()
    val (start, end) = Rtl.arrows(rtl)
    Surface(onClick = {}, modifier = modifier.fillMaxWidth().padding(vertical = 2.dp).spokenChoice(label, value)
        .onPreviewKeyEvent { e ->
            val step = Rtl.readingStep(e.nativeKeyEvent.keyCode, rtl)
            if (step == 0) false else { if (e.type == KeyEventType.KeyDown) onStep(step); true }
        },
        shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(12.dp)),
        colors = ClickableSurfaceDefaults.colors(containerColor = Color.Transparent, focusedContainerColor = look.ink.copy(alpha = .16f)),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.02f, pressedScale = 1.02f)) {
        Row(Modifier.padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Spacer(Modifier.width(24.dp))
            T(label, 21, look.text, modifier = Modifier.weight(1f))
            T(start, 16, look.sub)
            T(value, 20, look.text, FontWeight.Medium, Modifier.padding(horizontal = 12.dp))
            T(end, 16, look.sub)
        }
    }
}

@Composable
private fun VolumeRow(speaker: String, actual: Int, label: String, look: Look, modifier: Modifier) {
    var pending by remember { mutableStateOf<Int?>(null) }
    val shown = pending ?: actual
    LaunchedEffect(pending) {
        val p = pending ?: return@LaunchedEffect
        delay(400)
        ha()?.callService("media_player.volume_set", mapOf("entity_id" to speaker, "volume_level" to p / 100.0))
        delay(1500); pending = null                   // then trust the speaker's own value again
    }
    LevelRow(label, stringResource(R.string.rc_percent, shown.toString()), look, modifier) { step ->
        pending = RoomControlsLogic.stepVolume(shown, step)
    }
}

@Composable
private fun ClimateRow(s: EntityState, look: Look, modifier: Modifier) {
    val actual = RoomControlsLogic.target(s) ?: return
    var pending by remember { mutableStateOf<RoomControlsLogic.Target?>(null) }
    val shown = pending ?: actual
    LaunchedEffect(pending) {
        val p = pending ?: return@LaunchedEffect
        delay(800)
        ha()?.callService("climate.set_temperature", RoomControlsLogic.tempCall(s.id, p))
        delay(3000); pending = null
    }
    LevelRow(s.name, RoomControlsLogic.tempText(shown), look, modifier) { step ->
        pending = RoomControlsLogic.stepTemp(s, shown, step)
    }
}
