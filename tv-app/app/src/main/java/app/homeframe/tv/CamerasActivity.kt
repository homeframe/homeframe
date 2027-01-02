package app.homeframe.tv

import androidx.compose.ui.res.stringResource
import android.annotation.SuppressLint
import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.*
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.key.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.hls.HlsMediaSource
import androidx.media3.exoplayer.rtsp.RtspMediaSource
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import java.time.ZonedDateTime

/**
 * Where a camera's pictures come from: the addresses the hub works out from its Frigate
 * connection (config `camera_snapshot_base`, `camera_stream_base`). Null when it sent none,
 * which means there is no Frigate connection: a screen then says so instead of trying an
 * address that can't answer.
 */
object CameraUrls {
    /** The hub's address, for a base it sends relative ("/api/tv/frigate": a Frigate that needs a
     *  sign-in, read through the hub with this TV's token). Swappable for tests. */
    var hub: () -> String = { Prefs.hubUrl }

    private fun base(b: String): String? {
        val trimmed = b.trim().trimEnd('/').takeIf { it.isNotEmpty() } ?: return null
        return if (trimmed.startsWith("/")) hub().trimEnd('/').takeIf { it.isNotEmpty() }?.plus(trimmed) else trimmed
    }

    /** The hub's path for cameras it reads for a TV (the hub's tv/frigate_proxy.py). */
    const val HUB_CAMERAS = "/api/tv/frigate"

    /** A camera straight from Home Assistant (`camera.front_door`): a house without Frigate.
     *  A Frigate camera's name never has a dot. */
    fun fromHa(camera: String) = camera.startsWith("camera.")

    /** Frigate's latest frame of [camera], [height] pixels high; a Home Assistant camera's
     *  through the hub, whatever the Frigate connection. */
    fun snapshot(base: String, camera: String, height: Int): String? =
        base(if (fromHa(camera)) HUB_CAMERAS else base)?.let { "$it/$camera/latest.webp?h=$height" }

    /** [url] as asked for at [now]: never the same address twice. A reverse proxy in front of
     *  Frigate that caches pictures (Nginx Proxy Manager's "Cache Assets" keeps them 30 minutes,
     *  whatever Frigate says) answered every TV with one old frame, under LIVE. */
    fun fresh(url: String, now: Long): String = "$url${if ('?' in url) '&' else '?'}_=$now"

    /** go2rtc's RTSP restream of [camera] ([suffix]: "_sub", "_tv", "_main"). A Home Assistant
     *  camera's live video is Home Assistant's own HLS, relayed by the hub whatever the Frigate
     *  connection (tv/frigate_proxy.py); one Home Assistant cannot stream fails to start, and the
     *  TV shows its refreshing still ([Snapshot]) instead. */
    fun stream(base: String, camera: String, suffix: String = ""): String? =
        if (fromHa(camera) && Demo.active) DEMO_CLIP
        else if (fromHa(camera)) base(HUB_CAMERAS)?.let { "$it/$camera/live.m3u8" } else base(base)?.let { "$it/$camera$suffix" }

    /** The demo house's front door camera (Demo.kt): a few seconds of it in the app's own
     *  assets (frontend/demo/art), played over and over; the demo makes no network call. */
    const val DEMO_CLIP = "asset:///demo/art/door-live.mp4"

    /** Whether [url] is a clip in the app's assets (the demo's camera), not a camera's stream. */
    fun isClip(url: String) = url.startsWith("asset:")

    /** Whether [url] is HLS (a playlist), not RTSP: ExoPlayer's HLS source, with the TV's token. */
    fun isHls(url: String) = url.substringBefore('?').endsWith(".m3u8")

    /** What a request to [url] carries: this TV's token, when it goes to the hub. */
    fun hubHeaders(url: String, token: String = Prefs.tvToken): Map<String, String> {
        val h = hub().trimEnd('/')
        return if (h.isNotEmpty() && url.startsWith(h) && token.isNotEmpty()) mapOf("x-device-token" to token) else emptyMap()
    }

    /** Frigate's recent events. */
    fun events(base: String, limit: Int): String? = base(base)?.let { "$it/events?limit=$limit" }
}

/** The hub's reasons for no camera connection that this TV words itself (`camera_message_key`). */
object CameraReason {
    const val NO_FRIGATE = "no_frigate"

    /** Which words to say: a key this TV knows ([NO_FRIGATE]); else the hub's own words when it
     *  sent some (an older hub, or a reason this app does not know yet); else null, the plain
     *  "No camera connection". */
    fun pick(key: String, message: String): Pick = when {
        key == NO_FRIGATE -> Pick.NEED_FRIGATE
        message.isNotBlank() -> Pick.HUBS_WORDS
        else -> Pick.NO_CONNECTION
    }

    enum class Pick { NEED_FRIGATE, HUBS_WORDS, NO_CONNECTION }
}

/** What a screen with no camera connection says, in the TV's language: the hub's reason by its
 *  key, else its words, else "No camera connection" (#240). */
@Composable
fun noCameraConnection(): String {
    val config = Repo.bundle.collectAsState().value.config
    return when (CameraReason.pick(config.camera_message_key, config.camera_message)) {
        CameraReason.Pick.NEED_FRIGATE -> stringResource(R.string.cameras_need_frigate)
        CameraReason.Pick.HUBS_WORDS -> config.camera_message
        CameraReason.Pick.NO_CONNECTION -> stringResource(R.string.cameras_no_connection)
    }
}

/** A camera by the household's name for it (Connections → Camera names), else its own, tidied. */
fun camName(c: String) = Repo.bundle.value.config.camera_names[c]?.takeIf { it.isNotBlank() }
    ?: c.removePrefix("camera.").replace('_', ' ').replaceFirstChar { it.uppercase() }

/**
 * Live cameras. The grid shows every camera at once (sub streams, muted); OK opens one full
 * screen on its main stream with sound. In full screen ◀ ▶ switch camera, OK mutes, Back
 * returns to the grid (or home, when opened straight onto one camera).
 */
class CamerasActivity : ComponentActivity() {
    // The TV's language before Android 13, which has no per-app language (Language.kt)
    override fun attachBaseContext(base: android.content.Context) = super.attachBaseContext(AppLanguage.wrap(base))

    // Opened from a camera chip while something was playing: carry on with it afterwards.
    override fun onDestroy() {
        MediaControl.resume(this, intent.getStringExtra("resume"))
        super.onDestroy()
    }

    override fun onResume() { super.onResume(); window.decorView.post { A11yQuiet.apply(this) } }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Opened while the screensaver runs (the doorbell pop-up over it, Home Assistant's
        // show_camera): the screensaver ends, and the camera is in front (#379).
        if (ScreensaverExit.end(this)) setTurnScreenOn(true)
        val only = intent.getStringExtra("camera")
        setContent {
            // cameras are media: the media look (white on the dark grid), the theme's accent and face
            val b by Repo.bundle.collectAsState()
            val worn = rememberLook(b.config, b.world).media
            androidx.compose.runtime.CompositionLocalProvider(LocalLook provides worn) { DesignCanvas {
            val bundle by Repo.bundle.collectAsState()
            val look = LocalLook.current
            val cams = bundle.config.cameras
            val base = bundle.config.camera_stream_base
            var full by remember { mutableStateOf(only) }
            // The tile highlighted in the grid, by camera: back from full screen lands on it.
            var focusKey by remember { mutableStateOf(only ?: cams.firstOrNull()) }
            // Sound off stays off across cameras (◀ ▶) and back to the grid: switching camera used to
            // bring the sound back on with every new picture (2026-11-27)
            var muted by remember { mutableStateOf(BuildConfig.CAMERA_START_MUTED) }
            BackHandler(enabled = full != null && only == null) { full = null }
            Box(Modifier.fillMaxSize().background(Color(0xFF07090D))) {
                // One screen at a time: the Streamer has only a couple of hardware decoders.
                val f = full
                if (f != null) key(f) { FullCamera(f, cams, base, bundle.config.camera_snapshot_base, look, muted, { muted = it }) { full = it; focusKey = it } }
                else CameraGrid(cams, bundle.config.camera_favorites, base, bundle.config.camera_snapshot_base, look,
                    focusKey, { focusKey = it }) { cam -> focusKey = cam; full = cam }
            }
        } }
        }
    }
}

@Composable
private fun LiveDot() {
    // The device's animations off (ReduceMotion): a steady dot. (An infinite transition at a duration
    // scale of 0 jumps to its last keyframe and stays: the dot would sit there dimmed.)
    if (ReduceMotion.on) { Box(Modifier.size(9.dp).clip(RoundedCornerShape(50)).background(Color(0xFFFF4D4D))); return }
    val inf = rememberInfiniteTransition(label = "live")
    val a by inf.animateFloat(1f, .35f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "a")
    Box(Modifier.size(9.dp).graphicsLayer { alpha = a }.clip(RoundedCornerShape(50)).background(Color(0xFFFF4D4D)))
}

/**
 * The grid: [CAMS_PER_PAGE] tiles a page at most (camPages), each page's tiles as big as the
 * screen lets them be (gridFor), centered. The D-pad moves tile to tile and on to the next or
 * previous page at an edge (moveFocus). Every tile shows Frigate's snapshots; only the
 * highlighted one plays live, since the Streamer has a couple of hardware decoders. Hold OK
 * (or Menu) on a camera to make it a favorite: this TV's favorites come first.
 */
@Composable
private fun CameraGrid(cams: List<String>, favorites: List<String>, base: String, snaps: String, look: Look,
                       focusKey: String?, onFocusKey: (String) -> Unit, open: (String) -> Unit) {
    // The recent-activity tile reads Frigate's events: none without Frigate (Home Assistant's cameras)
    val pages = remember(cams, snaps) { camPages(cams, activity = snaps.isNotBlank()) }
    val requesters = remember { mutableMapOf<String, FocusRequester>() }
    fun req(key: String) = requesters.getOrPut(key) { FocusRequester() }
    // The page stays while the screen is open: it is the page of the tile last highlighted,
    // which full screen and back, or a favorite moving a camera, keep.
    val keyPage = pages.indexOfFirst { pg -> pg.any { it.key == focusKey } }
    // A highlighted camera that has gone (taken off this TV) leaves the page where it was.
    var lastPage by remember { mutableIntStateOf(0) }
    val page = (if (keyPage >= 0) keyPage else lastPage).coerceIn(0, pages.size - 1)
    SideEffect { lastPage = page }
    val tiles = pages[page]
    var menuFor by remember { mutableStateOf<String?>(null) }
    // The camera the header's favorite button acts on: the one highlighted last (DPAD-11: hold OK
    // was the only way to favorite one)
    var lastCam by remember { mutableStateOf(cams.firstOrNull()) }
    SideEffect { if (focusKey != null && focusKey in cams) lastCam = focusKey }
    val favCam = focusKey?.takeIf { it in cams } ?: lastCam
    fun toggle(cam: String) = Repo.patchConfig(buildJsonObject {
        put("camera_favorites", JsonArray(toggleFavorite(favorites, cam).map { JsonPrimitive(it) }))
    })
    val now = rememberNow()
    val gap = 18f
    Column(Modifier.fillMaxSize().padding(horizontal = SAFE_X, vertical = SAFE_Y)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            T(stringResource(R.string.cameras_title), 34, look.text, FontWeight.Light)
            Spacer(Modifier.width(18.dp)); LiveDot(); Spacer(Modifier.width(8.dp)); T(stringResource(R.string.cameras_live), 16, look.sub, FontWeight.Medium)
            Spacer(Modifier.weight(1f))
            favCam?.takeIf { it in cams }?.let { cam ->
                // Up from the top row reaches it; Down goes back to the tiles
                // Down goes back to the camera it names, not the tile under it at the right (Up from the
                // first tile and Down again landed on the last one, and the label changed, 2026-11-27)
                HeroButton(favoriteLabel(camName(cam), cam in favorites), look,
                    Modifier.focusProperties { down = if (tiles.any { it.key == cam }) req(cam).ifAttached() else FocusRequester.Default }) { toggle(cam) }
                Spacer(Modifier.width(28.dp))
            }
            if (pages.size > 1) { PageDots(page, pages.size, look); Spacer(Modifier.width(28.dp)) }
            T(Fmt.clock(now), 30, look.sub, FontWeight.Light)
        }
        Spacer(Modifier.height(22.dp))
        BoxWithConstraints(Modifier.fillMaxSize().padding(bottom = 28.dp), contentAlignment = Alignment.Center) {
            val grid = gridFor(tiles.size, maxWidth.value, maxHeight.value, gap)
            val colsOf = remember(pages, maxWidth, maxHeight) { pages.map { gridFor(it.size, maxWidth.value, maxHeight.value, gap).cols } }
            val rtl = isRtl()
            Column(Modifier.onPreviewKeyEvent { e ->
                // The grid's rows are Compose rows, mirrored on a right-to-left screen: tile 0 is on
                // the right there, so Left is the next tile (CamMove's LEFT / RIGHT are in tile order).
                val dir = when (e.key) {
                    Key.DirectionLeft, Key.DirectionRight -> if (Rtl.readingStep(e.key.nativeKeyCode, rtl) > 0) CamMove.RIGHT else CamMove.LEFT
                    Key.DirectionUp -> CamMove.UP; Key.DirectionDown -> CamMove.DOWN; else -> null
                } ?: return@onPreviewKeyEvent false
                if (e.type != KeyEventType.KeyDown || tiles.isEmpty()) return@onPreviewKeyEvent true
                val at = CamSpot(page, tiles.indexOfFirst { it.key == focusKey }.coerceAtLeast(0))
                // nothing above in the grid: let focus go on up to the header's favorite button
                if (dir == CamMove.UP && upLeavesGrid(at, pages.map { it.size }, colsOf)) return@onPreviewKeyEvent false
                val to = moveFocus(at, dir, pages.map { it.size }, colsOf)
                val key = pages[to.page][to.index].key
                onFocusKey(key)
                // Another page: it is composed first, and focused below once it is.
                if (to.page == page) runCatching { req(key).requestFocus() }
                true
            }, verticalArrangement = Arrangement.spacedBy(gap.dp)) {
                for (r in 0 until grid.rows) Row(horizontalArrangement = Arrangement.spacedBy(gap.dp)) {
                    for (c in 0 until minOf(grid.cols, tiles.size - r * grid.cols)) {
                        val tile = tiles[r * grid.cols + c]
                        val size = Modifier.size(grid.tileW.dp, grid.tileH.dp)
                        key(tile.key) {
                            val focus = Modifier.focusAnchor(req(tile.key))
                            when (tile) {
                                is CamTile.Activity -> ActivityTile(snaps, cams, look, size.then(focus)) { onFocusKey(tile.key) }
                                is CamTile.Camera -> CameraTile(tile.name, tile.name in favorites, base, snaps, look, size.then(focus),
                                    onFocused = { onFocusKey(tile.key) }, open = { open(tile.name) }, menu = { menuFor = tile.name })
                            }
                        }
                    }
                }
            }
        }
    }
    // Onto the highlighted tile when the screen opens and when the page turns.
    LaunchedEffect(page, tiles) {
        withFrameNanos { }
        val key = tiles.firstOrNull { it.key == focusKey }?.key ?: tiles.firstOrNull()?.key ?: return@LaunchedEffect
        runCatching { req(key).requestFocus() }
    }
    menuFor?.let { cam ->
        val fav = cam in favorites
        TileMenu(camName(cam), look, listOf(
            MenuItem(stringResource(if (fav) R.string.cameras_favorite_remove else R.string.cameras_favorite_add)) { toggle(cam) },
            MenuItem(stringResource(R.string.cameras_full_screen)) { open(cam) },
        )) {
            menuFor = null
            runCatching { req(cam).requestFocus() }
        }
    }
}

/** Which page of how many: a dot each, the current one long (the camera grid, the room's controls). */
@Composable
fun PageDots(page: Int, pages: Int, look: Look) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (p in 0 until pages) Box(Modifier.size(if (p == page) 22.dp else 8.dp, 8.dp).clip(RoundedCornerShape(50))
            .background(look.text.copy(alpha = if (p == page) .9f else .35f)))
        Spacer(Modifier.width(6.dp))
        T("${page + 1} / $pages", 16, look.sub, FontWeight.Medium)
    }
}

/** One camera: snapshots, live video once highlighted a moment, its name; OK opens it, held OK its menu. */
@Composable
private fun CameraTile(cam: String, favorite: Boolean, base: String, snaps: String, look: Look, modifier: Modifier,
                       onFocused: () -> Unit, open: () -> Unit, menu: () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    // OK held: the menu opens while it is still down, and its key-up must not open the camera.
    var held by remember { mutableStateOf(false) }
    // the device's animations off (ReduceMotion): the ring alone says which tile is highlighted
    val scale by animateFloatAsState(if (focused && !ReduceMotion.on) 1.025f else 1f, spring(stiffness = Spring.StiffnessMediumLow), label = "s")
    Box(modifier.graphicsLayer { scaleX = scale; scaleY = scale }
        .clip(RoundedCornerShape(18.dp))
        .border(if (focused) 3.dp else 1.dp, if (focused) look.accent else Color.White.copy(alpha = .08f), RoundedCornerShape(18.dp))
        // The menu's dialog takes focus, and with it OK's key-up: nothing left to swallow.
        .onFocusChanged { focused = it.isFocused; if (it.isFocused) onFocused() else held = false }
        .onKeyEvent { e ->
            val ok = e.key == Key.DirectionCenter || e.key == Key.Enter
            when {
                ok && e.type == KeyEventType.KeyDown && (e.nativeKeyEvent.isLongPress || e.nativeKeyEvent.repeatCount > 0) -> {
                    if (!held) { held = true; menu() }; true
                }
                ok && e.type == KeyEventType.KeyUp -> { if (held) held = false else open(); true }
                e.key == Key.Menu -> { if (e.type == KeyEventType.KeyUp) menu(); true }
                else -> false
            }
        }
        // one thing to a screen reader: the camera's name, whether it is a favorite, OK and hold-OK
        .spokenTarget(if (favorite) androidx.compose.ui.res.stringResource(R.string.a11y_favorite_camera, camName(cam)) else camName(cam),
            button = true, press = open, hold = menu)
        .focusable()) {
        // Every tile: Frigate snapshots a few times a second (no decoder needed).
        // The highlighted tile upgrades to real live video after a moment.
        Snapshot(CameraUrls.snapshot(snaps, cam, 480), Modifier.fillMaxSize())
        var live by remember { mutableStateOf(false) }
        // a Home Assistant camera that cannot stream: its stills stay, without asking again
        var stillsOnly by remember { mutableStateOf(false) }
        LaunchedEffect(focused) { live = false; if (focused) { delay(700); live = true } }
        val stream = CameraUrls.stream(base, cam, "_sub")
        if (live && stream != null && !stillsOnly) CameraStream(stream, Modifier.fillMaxSize(), audio = false, showStatus = false,
            onFail = { if (CameraUrls.fromHa(cam)) stillsOnly = true })
        Box(Modifier.fillMaxWidth().height(70.dp).align(Alignment.BottomStart)
            .background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .7f)))))
        Row(Modifier.align(Alignment.BottomStart).padding(16.dp, 12.dp), verticalAlignment = Alignment.CenterVertically) {
            if (favorite) { T("★", 18, look.accentText); Spacer(Modifier.width(8.dp)) }
            T(camName(cam), 20, Color.White, FontWeight.Medium)
        }
    }
}

@Composable
private fun FullCamera(cam: String, cams: List<String>, base: String, snaps: String, look: Look, muted: Boolean,
                       setMuted: (Boolean) -> Unit, switch: (String) -> Unit) {
    var chrome by remember { mutableStateOf(true) }
    var poke by remember { mutableIntStateOf(0) }
    LaunchedEffect(poke, cam) { chrome = true; delay(4000); chrome = false }
    val focus = remember { FocusRequester() }
    val now = rememberNow()
    val rtl = isRtl()
    // A Home Assistant camera's live video: tried again when it doesn't start (#378)
    val ha = CameraUrls.fromHa(cam)
    val live = rememberLiveVideo(cam)
    // a Frigate camera's: whether a frame is playing (its player reconnects by itself)
    var frigateFrame by remember(cam) { mutableStateOf(false) }
    val label = if (ha) live.state.label else if (frigateFrame) LiveLabel.LIVE else LiveLabel.STARTING
    Box(Modifier.fillMaxSize().focusRequester(focus).onKeyEvent { e ->
        if (e.type != KeyEventType.KeyDown) return@onKeyEvent false
        poke++
        val i = cams.indexOf(cam)
        when (e.key) {
            // the next camera in reading order (Left on a right-to-left screen, as the grid runs)
            Key.DirectionRight, Key.DirectionLeft -> { switch(cams[(i + Rtl.readingStep(e.key.nativeKeyCode, rtl)).mod(cams.size)]); true }
            // live video isn't available: OK tries again (there is no sound to mute)
            Key.DirectionCenter, Key.Enter -> { if (ha && live.state.gaveUp) live.tryAgain() else setMuted(!muted); true }
            else -> false
        }
    }.spokenTarget(camName(cam)).focusable()) {
        // <cam>_tv is a TV-friendly copy of the main stream (AAC audio, see Frigate's go2rtc
        // config); cameras without one fall back to the main stream.
        var suffix by remember(cam) { mutableStateOf("_tv") }
        val stream = CameraUrls.stream(base, cam, suffix)
        val still = CameraUrls.snapshot(snaps, cam, 1080)
        if (stream == null) CameraMessage(noCameraConnection(), Modifier.fillMaxSize())
        else if (ha) HaLiveVideo(cam, stream, still, audio = !muted, live = live, modifier = Modifier.fillMaxSize())
        else CameraStream(stream, Modifier.fillMaxSize(), audio = !muted, fit = true, still = still,
            onFail = { if (suffix == "_tv") suffix = "_main" }, onLive = { frigateFrame = it })
        AnimatedVisibility(chrome, enter = fadeIn(tween(200)), exit = fadeOut(tween(600))) {
            Box(Modifier.fillMaxSize()) {
                Box(Modifier.fillMaxWidth().height(180.dp).background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .75f), Color.Transparent))))
                Box(Modifier.fillMaxWidth().height(150.dp).align(Alignment.BottomStart)
                    .background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .75f)))))
                Row(Modifier.padding(horizontal = SAFE_X, vertical = SAFE_Y), verticalAlignment = Alignment.CenterVertically) {
                    T(camName(cam), 36, Color.White, FontWeight.Light)
                    // LIVE only over a playing frame, never over a still (#378): what is on screen
                    // otherwise is said over the picture (HaLiveVideo, CameraStream's status)
                    if (label == LiveLabel.LIVE) {
                        Spacer(Modifier.width(18.dp)); LiveDot(); Spacer(Modifier.width(8.dp)); T(stringResource(R.string.cameras_live), 16, Color.White.copy(alpha = .8f), FontWeight.Medium)
                    }
                    Spacer(Modifier.weight(1f))
                    T(Fmt.time(now), 26, Color.White.copy(alpha = .8f))
                }
                Row(Modifier.align(Alignment.BottomStart).padding(horizontal = SAFE_X, vertical = SAFE_Y), verticalAlignment = Alignment.CenterVertically) {
                    T(stringResource(if (muted) R.string.cameras_sound_off else R.string.cameras_sound_on), 18, Color.White, FontWeight.Medium,
                        Modifier.clip(RoundedCornerShape(50)).background(Color.White.copy(alpha = .16f)).padding(16.dp, 6.dp))
                    Spacer(Modifier.width(22.dp))
                    T(stringResource(when { label == LiveLabel.UNAVAILABLE -> R.string.cameras_hint_try_again
                        muted -> R.string.cameras_hint_unmute; else -> R.string.cameras_hint_mute }), 17, Color.White.copy(alpha = .7f))
                    Spacer(Modifier.weight(1f))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        cams.forEach { c -> Box(Modifier.size(if (c == cam) 22.dp else 8.dp, 8.dp).clip(RoundedCornerShape(50))
                            .background(Color.White.copy(alpha = if (c == cam) .9f else .35f))) }
                    }
                }
            }
        }
    }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
}

// AndroidView sizes the player from its modifier, so there is no parent to inflate against.
@SuppressLint("InflateParams")
private fun inflatePlayer(ctx: Context) = android.view.LayoutInflater.from(ctx).inflate(R.layout.camera_player, null) as PlayerView

@androidx.annotation.OptIn(UnstableApi::class)
@Composable
fun CameraStream(url: String, modifier: Modifier, audio: Boolean = false, fit: Boolean = false, showStatus: Boolean = true,
                 still: String? = null, onFail: (androidx.media3.common.PlaybackException) -> Unit = {},
                 onLive: (Boolean) -> Unit = {}) {
    val ctx = LocalContext.current
    var ready by remember(url) { mutableStateOf(false) }
    var failed by remember(url) { mutableStateOf(false) }
    var errors by remember(url) { mutableIntStateOf(0) }
    // A Home Assistant camera's HLS (through the hub, with this TV's token): one player for both
    // tracks, as Home Assistant packs them together; its sound is its volume.
    val hls = CameraUrls.isHls(url)
    val clip = CameraUrls.isClip(url)
    // Tapo/go2rtc audio and video timestamps don't share a clock, so one player holding both
    // freezes the picture waiting for audio. Video and sound each get their own session.
    fun build(kind: Int?, onFirst: () -> Unit = {}) = Players.builder(ctx)
        // short: a camera is live; its own durations, still under the heap's cap (#377)
        .setLoadControl(Players.loadControl(ctx, 500, 2000, 300, 300))
        .build().apply {
            if (kind != null) trackSelectionParameters = trackSelectionParameters.buildUpon()
                .setTrackTypeDisabled(if (kind == C.TRACK_TYPE_VIDEO) C.TRACK_TYPE_AUDIO else C.TRACK_TYPE_VIDEO, true).build()
            // Home Assistant answers the first playlist only once the camera has a whole segment:
            // longer waits than Media3's 8 s (LiveRetry.HLS_READ_TIMEOUT_MS says why, #378)
            setMediaSource(if (hls) HlsMediaSource.Factory(DefaultHttpDataSource.Factory()
                    .setConnectTimeoutMs(LiveRetry.HLS_CONNECT_TIMEOUT_MS).setReadTimeoutMs(LiveRetry.HLS_READ_TIMEOUT_MS)
                    .setDefaultRequestProperties(CameraUrls.hubHeaders(url))).createMediaSource(MediaItem.fromUri(url))
                else if (clip) androidx.media3.exoplayer.source.ProgressiveMediaSource.Factory(androidx.media3.datasource.DefaultDataSource.Factory(ctx))
                    .createMediaSource(MediaItem.fromUri(url))
                else RtspMediaSource.Factory().setForceUseRtpTcp(true).createMediaSource(MediaItem.fromUri(url)))
            if (clip) repeatMode = Player.REPEAT_MODE_ONE
            addListener(object : Player.Listener {
                override fun onRenderedFirstFrame() { onFirst() }
                override fun onPlayerError(error: androidx.media3.common.PlaybackException) {
                    failed = true; errors++
                    if (kind != C.TRACK_TYPE_AUDIO) onLive(false)
                    if (!ready) onFail(error)
                }
            })
            playWhenReady = true
            prepare()
        }
    // a frame on screen: live (again, after a reconnect)
    val player = remember(url) { build(if (hls) null else C.TRACK_TYPE_VIDEO) { ready = true; onLive(true) } }
    val sound = remember(url, audio) { if (audio && !hls && !clip) build(C.TRACK_TYPE_AUDIO) else null }
    DisposableEffect(player, audio) {
        if (hls) {
            player.volume = if (audio) 1f else 0f
            if (audio) {
                player.setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
                OwnSession.cameraSounds.value++
            }
        }
        onDispose { if (hls && audio) OwnSession.cameraSounds.value-- }
    }
    DisposableEffect(sound) {
        sound?.setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
        // a camera with its sound on is media somebody chose: the session says playing (#107)
        if (sound != null) OwnSession.cameraSounds.value++
        onDispose { sound?.release(); if (sound != null) OwnSession.cameraSounds.value-- }
    }
    // go2rtc drops a consumer now and then: back off and reconnect
    LaunchedEffect(errors) { if (errors > 0) { delay(1500L * errors.coerceAtMost(5)); player.prepare(); sound?.prepare() } }
    DisposableEffect(url) { onDispose { player.release() } }
    // the camera grid behind Home or a channel: no stream per tile kept running
    StopWhileHidden(player, sound)
    Box(modifier.background(if (showStatus) Color(0xFF11151C) else Color.Transparent)) {
        // [still]: the camera's latest snapshot until the video's first frame, so opening a camera
        // shows the picture at once instead of an empty box for the 2-4 s RTSP takes (RESP-3;
        // office Streamer 2026-11-27). The player stays invisible until then (its shutter is black).
        if (still != null && !ready) Snapshot(still, Modifier.fillMaxSize(),
            if (fit) androidx.compose.ui.layout.ContentScale.Fit else androidx.compose.ui.layout.ContentScale.Crop)
        AndroidView(modifier = Modifier.fillMaxSize().graphicsLayer { alpha = if (ready || showStatus && still == null) 1f else 0f }
            .clip(RoundedCornerShape(if (fit) 0.dp else 18.dp)), factory = { inflatePlayer(it).apply {
            resizeMode = if (fit) AspectRatioFrameLayout.RESIZE_MODE_FIT else AspectRatioFrameLayout.RESIZE_MODE_ZOOM
            this.player = player
        } })
        if (showStatus) AnimatedVisibility(!ready, Modifier.align(Alignment.Center), exit = fadeOut(tween(300))) {
            T(stringResource(if (failed) R.string.cameras_reconnecting else R.string.cameras_connecting), 18, Color.White.copy(alpha = if (still != null) .85f else .55f),
                modifier = if (still != null) Modifier.clip(RoundedCornerShape(50)).background(Color.Black.copy(alpha = .55f)).padding(16.dp, 6.dp) else Modifier)
        }
    }
}

/** A Home Assistant camera's live video, as it goes ([LiveTry]): hoisted, so the screen's LIVE
 *  label and its OK (Try again) read it. */
@Stable
class LiveVideo(private val clock: () -> Long = { android.os.SystemClock.elapsedRealtime() }) {
    var state by mutableStateOf(LiveTry(openedAt = clock()))
        private set
    /** Why the last start failed, for the hub when it gives up (PlaybackWhy). */
    var why: String = ""
    fun update(f: (LiveTry) -> LiveTry) { state = f(state) }
    fun failed() = update { it.onFailed(clock()) }
    fun tryAgain() = update { it.tryAgain(clock()) }
}

@Composable
fun rememberLiveVideo(camera: String) = remember(camera) { LiveVideo() }

/**
 * A Home Assistant camera's live video full size (#378): its still until a frame plays,
 * "Starting live video…" while it starts, started again a few times when it doesn't
 * ([LiveRetry]), then its still with "Live video isn't available", and OK (the screen's,
 * [LiveVideo.tryAgain]) tries again. Why it gave up goes to the hub's TV history
 * (`camera_video`: the admin's Screens → TV check-in → Show recent events) and the TV's log.
 */
@Composable
fun HaLiveVideo(camera: String, stream: String, still: String?, audio: Boolean, live: LiveVideo, modifier: Modifier,
                compact: Boolean = false) {
    val s = live.state
    val kind = when { CameraUrls.isClip(stream) -> "clip"; CameraUrls.isHls(stream) -> "HLS"; else -> "RTSP" }
    // when the still on screen was taken (#382): the hub's X-Picture-Taken; null from an older hub
    var taken by remember(camera) { mutableStateOf<Long?>(null) }
    Box(modifier) {
        if (s.playing) key(s.attempt) {
            CameraStream(stream, Modifier.fillMaxSize(), audio = audio, fit = true, showStatus = false, still = still,
                onFail = { e ->
                    live.why = PlaybackWhy.describe(camera, kind, e.errorCodeName, PlaybackWhy.causes(e.cause), s.failures + 1)
                    android.util.Log.w("CameraLive", "start ${s.attempt} failed: ${live.why}")
                    live.failed()
                },
                onLive = { on -> live.update { if (on) it.onFrame() else it.onLost() } })
            // nothing on screen after a good while: this start counts as failed too
            LaunchedEffect(Unit) {
                delay(LiveRetry.ATTEMPT_MS)
                if (!live.state.framed && live.state.playing) {
                    live.why = PlaybackWhy.describe(camera, kind, "no frame in ${LiveRetry.ATTEMPT_MS / 1000} s", emptyList(), s.failures + 1)
                    android.util.Log.w("CameraLive", "start ${s.attempt}: ${live.why}")
                    live.failed()
                }
            }
        } else if (still != null) Snapshot(still, Modifier.fillMaxSize(), androidx.compose.ui.layout.ContentScale.Fit,
            onTaken = { taken = it })
        else CameraMessage(noCameraConnection(), Modifier.fillMaxSize())
        LaunchedEffect(s.waiting, s.attempt) { if (s.waiting) { delay(s.nextInMs); live.update { it.next() } } }
        LaunchedEffect(s.gaveUp) {
            if (s.gaveUp) {
                android.util.Log.w("CameraLive", "gave up: ${live.why}")
                HubService.instance?.hub?.event("camera_video", live.why)
            }
        }
        val pill = Modifier.clip(RoundedCornerShape(if (compact) 14.dp else 18.dp)).background(Color.Black.copy(alpha = .62f))
        when (s.label) {
            LiveLabel.LIVE -> {}
            LiveLabel.STARTING -> T(stringResource(if (s.framed) R.string.cameras_reconnecting else R.string.cameras_starting), if (compact) 16 else 18, Color.White.copy(alpha = .85f),
                modifier = Modifier.align(Alignment.Center).then(pill).padding(16.dp, 6.dp)
                    .semantics { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite })
            LiveLabel.UNAVAILABLE -> Column(Modifier.align(Alignment.Center).then(pill).padding(if (compact) 18.dp else 26.dp, if (compact) 12.dp else 18.dp)
                .semantics(mergeDescendants = true) { liveRegion = androidx.compose.ui.semantics.LiveRegionMode.Polite },
                horizontalAlignment = Alignment.CenterHorizontally) {
                T(stringResource(R.string.cameras_no_live), if (compact) 20 else 26, Color.White, FontWeight.Medium)
                if (still != null) {
                    Spacer(Modifier.height(6.dp))
                    // its age, said again each half minute while it shows
                    var now by remember { mutableStateOf(System.currentTimeMillis() / 1000) }
                    LaunchedEffect(Unit) { while (true) { delay(30_000); now = System.currentTimeMillis() / 1000 } }
                    T(PictureAge.line(Words.say, taken, now), if (compact) 15 else 18, Color.White.copy(alpha = .85f), maxLines = 2)
                }
                Spacer(Modifier.height(10.dp))
                T(stringResource(R.string.cameras_ok_try_again), if (compact) 15 else 17, Color.White.copy(alpha = .7f), FontWeight.Medium)
            }
        }
    }
}

/** Each camera's latest frame, whatever size it was fetched at (a handful of cameras: no eviction). */
private object SnapCache { val last = java.util.concurrent.ConcurrentHashMap<String, androidx.compose.ui.graphics.ImageBitmap>() }

// Signs a request to the hub with this TV's token (a signed-in Frigate's frames come through it).
private val snapHttp = okhttp3.OkHttpClient.Builder().addInterceptor(DemoNet).callTimeout(java.time.Duration.ofSeconds(4))
    .addInterceptor { chain ->
        val req = chain.request()
        val hub = Prefs.hubUrl
        chain.proceed(if (hub.isNotEmpty() && req.url.toString().startsWith(hub))
            req.newBuilder().header("x-device-token", Prefs.tvToken).build() else req)
    }.build()

/**
 * A camera tile drawn from Frigate's latest frame, refreshed about three times a second.
 * [url] null: there is no Frigate connection, and the tile says so. A frame that doesn't
 * come is retried every few seconds, and the tile says it can't reach the camera.
 */
@Composable
fun Snapshot(url: String?, modifier: Modifier, scale: androidx.compose.ui.layout.ContentScale = androidx.compose.ui.layout.ContentScale.Crop,
             onTaken: (Long?) -> Unit = {}) {
    // starts from the camera's last frame at any size (the grid's tile, when a camera opens full
    // screen): the first fetch takes ~1 s, an empty box until then
    val camKey = url?.substringBefore('?')
    var img by remember(url) { mutableStateOf(camKey?.let { SnapCache.last[it] }) }
    var missed by remember(url) { mutableStateOf(false) }
    if (url != null) LaunchedEffect(url) {
        while (true) {
            val b = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                runCatching {
                    snapHttp.newCall(okhttp3.Request.Builder().url(CameraUrls.fresh(url, System.currentTimeMillis())).build()).execute().use { r ->
                        if (!r.isSuccessful) null
                        else r.body?.bytes()?.let { android.graphics.BitmapFactory.decodeByteArray(it, 0, it.size) }
                            ?.let { it to PictureAge.parse(r.header(PictureAge.HEADER)) }
                    }
                }.getOrNull()
            }?.let { (bitmap, taken) -> onTaken(taken); bitmap }
            // only tile-sized frames are kept (a full-screen one is ~8 MB)
            if (b != null) img = b.asImageBitmap().also { i -> if (b.height <= 600) camKey?.let { SnapCache.last[it] = i } }
            missed = b == null
            delay(if (b != null) 300 else 3000)
        }
    }
    val i = img
    if (i != null) androidx.compose.foundation.Image(i, null, modifier.background(Color(0xFF11151C)),
        contentScale = scale)
    else CameraMessage(when { url == null -> noCameraConnection(); missed -> stringResource(R.string.cameras_cant_reach); else -> stringResource(R.string.cameras_connecting) }, modifier)
}

/** What a camera's place shows instead of its picture. */
@Composable
fun CameraMessage(text: String, modifier: Modifier) {
    Box(modifier.background(Color(0xFF11151C)), contentAlignment = Alignment.Center) {
        T(text, 18, Color.White.copy(alpha = .55f))
    }
}

private val NOISE = setOf("speech", "car", "bark", "yell", "scream", "music", "fire_alarm", "motorcycle", "truck", "bus", "")

private data class CamEvent(val label: String, val camera: String, val start: Double)

/** The grid's last tile: the last few things Frigate saw on this TV's cameras, and where. */
@Composable
private fun ActivityTile(snaps: String, cams: List<String>, look: Look, modifier: Modifier, onFocused: () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    var events by remember { mutableStateOf<List<CamEvent>>(emptyList()) }
    val url = CameraUrls.events(snaps, 60)
    if (url != null) LaunchedEffect(url, cams) {
        while (true) {
            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                runCatching {
                    snapHttp.newCall(okhttp3.Request.Builder().url(url).build()).execute().use { r ->
                        val a = org.json.JSONArray(r.body?.string() ?: "[]")
                        val out = mutableListOf<CamEvent>()
                        for (k in 0 until a.length()) {
                            val o = a.getJSONObject(k)
                            val who = o.optString("sub_label").takeIf { it.isNotBlank() && it != "null" }
                                ?: o.optJSONArray("sub_label")?.optString(0)
                            out += CamEvent(who ?: o.optString("label"), o.optString("camera"), o.optDouble("start_time"))
                        }
                        // one line per camera+label run, newest first
                        // what's worth knowing: people (and named faces), packages, animals. Audio
                        // labels picked up rain as "speech" and a parked car is re-seen all day.
                        events = out.filter { it.label.lowercase() !in NOISE && it.camera in cams }.distinctBy { it.label to it.camera }.take(5)
                    }
                }
            }
            delay(15_000)
        }
    }
    Column(modifier.clip(RoundedCornerShape(18.dp)).background(Color.White.copy(alpha = .05f))
        .border(if (focused) 3.dp else 1.dp, if (focused) look.accent else Color.White.copy(alpha = .08f), RoundedCornerShape(18.dp))
        .onFocusChanged { focused = it.isFocused; if (it.isFocused) onFocused() }.spokenTarget().focusable()
        .padding(24.dp, 20.dp)) {
        T(stringResource(R.string.cameras_recent), 14, look.sub, FontWeight.Medium)
        Spacer(Modifier.height(12.dp))
        if (events.isEmpty()) T(if (url == null) noCameraConnection() else stringResource(R.string.cameras_nothing_seen), 20, look.sub)
        for (e in events) Row(Modifier.padding(vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
            T(e.label.replaceFirstChar { it.uppercase() }, 20, look.text, modifier = Modifier.weight(1f))
            T(camName(e.camera), 16, look.sub)
            T("  ·  " + ago(e.start), 16, look.sub)
        }
    }
}

private fun ago(epoch: Double): String {
    val m = ((System.currentTimeMillis() / 1000.0 - epoch) / 60).toLong()
    return when { m < 1 -> "now"; m < 60 -> "${m}m"; m < 1440 -> "${m / 60}h"; else -> "${m / 1440}d" }
}
