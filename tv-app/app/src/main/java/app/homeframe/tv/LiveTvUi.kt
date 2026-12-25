package app.homeframe.tv

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import coil.compose.AsyncImage
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.common.C
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.AspectRatioFrameLayout
import androidx.media3.ui.PlayerView
import androidx.tv.material3.Border
import androidx.tv.material3.Card
import androidx.tv.material3.CardDefaults
import kotlinx.coroutines.delay
import java.time.Instant
import java.time.ZoneId

/** "S2 · E3" in the TV's words, or null for a film. */
@Composable
private fun seasonEpisode(p: LiveTv.Program): String? = when {
    p.season != null && p.episode != null -> stringResource(R.string.live_season_episode, p.season.toString(), p.episode.toString())
    p.episode != null -> stringResource(R.string.live_episode, p.episode.toString())
    else -> null
}

/** What is on [c] now; an antenna station with no guide shows its network (docs/LIVE-TV-API.md). */
@Composable
private fun nowOf(c: LiveTv.Channel): String = if (c.now == null && c.affiliate.isNotBlank()) c.affiliate else titleOf(c.now)

/** What a program is called on a card: its title, else the words for a break or a hand-over. */
@Composable
private fun titleOf(p: LiveTv.Program?): String = when {
    p == null -> stringResource(R.string.live_nothing)
    p.title.isNotBlank() -> p.title
    p.kind == "flex" -> stringResource(R.string.live_break)
    else -> stringResource(R.string.live_nothing)
}

private fun clockAt(ms: Long): String = Fmt.time(Instant.ofEpochMilli(ms).atZone(ZoneId.systemDefault()))

/** The time, ticking once [every] ms, for the progress bars. */
@Composable
private fun ticking(every: Long = 15_000L): Long {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(every); now = System.currentTimeMillis() } }
    return now
}

/**
 * The home screen's Live TV row: a card per channel (its number and name, what is on now with a
 * thin progress bar, what comes next). OK plays it in [LiveTvActivity]. Read again about once a
 * minute, and just after a program on one of them ends. Nothing shows until Tunarr has channels.
 */
@Composable
fun LiveTvRow(look: Look) {
    val ctx = LocalContext.current
    val list by LiveTv.channels.collectAsState()
    LaunchedEffect(Unit) {
        while (true) {
            LiveTv.load(force = true)
            delay(LiveTv.nextRead(LiveTv.channels.value, System.currentTimeMillis()))
        }
    }
    val now = ticking()
    val shown = remember(list, now / 60_000) { LiveTv.at(list, now) }
    if (shown.isEmpty()) return
    val rowState = rememberLazyListState()
    val mem = remember(rowState) { RowMemory(rowState) }
    Column {
        T(stringResource(R.string.live_row), 20, look.text, FontWeight.Medium, Modifier.padding(start = SAFE_X, bottom = 2.dp))
        LazyRow(Modifier.fillMaxWidth().height(132.dp).rowEdges(enter = { mem.enter() }), state = rowState,
            horizontalArrangement = Arrangement.spacedBy(14.dp),
            contentPadding = PaddingValues(vertical = 10.dp, horizontal = SAFE_X), verticalAlignment = Alignment.CenterVertically) {
            // the guide grid first (#310, LiveGuideUi.kt)
            item(key = "\u0000guide") { GuideCard(look, Modifier.homeFocus("live:guide").onFocusChanged { if (it.isFocused) mem.saw("\u0000guide", "live:guide") }) }
            items(shown, key = { it.id }) { c -> ChannelCard(c, look, now, Modifier.homeFocus("live:${c.id}")
                .onFocusChanged { if (it.isFocused) mem.saw(c.id, "live:${c.id}") }) { LiveTvActivity.open(ctx, c.id) } }
        }
    }
}

@Composable
private fun ChannelCard(c: LiveTv.Channel, look: Look, now: Long, modifier: Modifier, onClick: () -> Unit) {
    Card(onClick = onClick, modifier = modifier.width(340.dp).height(108.dp),
        shape = CardDefaults.shape(RoundedCornerShape(12.dp)),
        scale = CardDefaults.scale(focusedScale = 1.06f, pressedScale = 1.06f * PRESSED),
        border = CardDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent))),
        colors = CardDefaults.colors(containerColor = look.glassFill, focusedContainerColor = look.cardFocused)) {
        Row(Modifier.fillMaxSize().padding(start = 12.dp, end = 14.dp, top = 10.dp, bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        ChannelMark(c, look, 56.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                c.number?.let { T(it.toString(), 15, look.onAccent, FontWeight.Medium,
                    Modifier.clip(RoundedCornerShape(6.dp)).background(look.accent).padding(7.dp, 1.dp)) }
                if (c.number != null) Spacer(Modifier.width(8.dp))
                T(c.name, 15, look.sub)
            }
            Spacer(Modifier.height(4.dp))
            T(nowOf(c), 19, look.text, FontWeight.Medium)
            Spacer(Modifier.height(6.dp))
            Box(Modifier.fillMaxWidth().height(3.dp).clip(RoundedCornerShape(50)).background(look.text.copy(alpha = .18f))) {
                Box(Modifier.fillMaxHeight().fillMaxWidth(LiveTv.progress(c.now, now)).background(look.accent))
            }
            Spacer(Modifier.height(5.dp))
            val later = c.next
            if (later != null) T(stringResource(R.string.live_next, clockAt(later.start), titleOf(later)), 14, look.sub)
        }
        }
    }
}

/**
 * The channel's logo, from Tunarr (the server sends its address; Coil keeps it in its memory and
 * disk caches, so it is fetched once), on a soft tile; its initials there when it has none, or
 * until the logo has loaded, or when it fails ([LiveTv.monogram]).
 */
@Composable
private fun ChannelMark(c: LiveTv.Channel, look: Look, size: androidx.compose.ui.unit.Dp) {
    val ctx = LocalContext.current
    var loaded by remember(c.logo) { mutableStateOf(false) }
    Box(Modifier.size(size).clip(RoundedCornerShape(10.dp)).background(look.text.copy(alpha = .10f)), contentAlignment = Alignment.Center) {
        if (!loaded) T(LiveTv.monogram(c.name, c.number), 20, look.text.copy(alpha = .85f), FontWeight.Medium)
        if (c.logo.isNotBlank() && !Demo.active) AsyncImage(model = Images.cover(ctx, c.logo), contentDescription = null,
            modifier = Modifier.fillMaxSize().padding(6.dp), contentScale = ContentScale.Fit, onSuccess = { loaded = true }, onError = { loaded = false })
    }
}

/**
 * A channel full screen, played from Tunarr's own HLS stream with the app's player (Media3, as
 * the cameras are). Up and Down (and the remote's channel keys) change channel, OK shows what is
 * on, Back goes home. In the demo house nothing streams: the channel's card fills the screen.
 */
class LiveTvActivity : ComponentActivity() {
    override fun attachBaseContext(base: Context) = super.attachBaseContext(AppLanguage.wrap(base))

    override fun onResume() {
        super.onResume(); window.decorView.post { A11yQuiet.apply(this) }
        LiveTv.watching.value = channel.value.ifEmpty { null }
    }

    override fun onPause() { LiveTv.watching.value = null; super.onPause() }

    // A channel behind another screen (the morning brief, cameras, Home) is not watched, and
    // its stream would keep Tunarr transcoding: it closes; the Live TV row opens it again.
    override fun onStop() { super.onStop(); if (!isChangingConfigurations) finish() }

    private val channel = mutableStateOf("")
    private val banner = mutableLongStateOf(0L)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        channel.value = intent.getStringExtra(EXTRA).orEmpty()
        banner.longValue = System.currentTimeMillis()
        setContent {
            val b by Repo.bundle.collectAsState()
            val worn = rememberLook(b.config, b.world).media
            CompositionLocalProvider(LocalLook provides worn) { DesignCanvas { LiveScreen(channel.value, banner.longValue) } }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra(EXTRA)?.let { channel.value = it; banner.longValue = System.currentTimeMillis(); LiveTv.watching.value = it }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        val delta = when (keyCode) {
            KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_CHANNEL_UP, KeyEvent.KEYCODE_PAGE_UP -> 1
            KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_CHANNEL_DOWN, KeyEvent.KEYCODE_PAGE_DOWN -> -1
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_INFO -> 0
            // the guide grid (#310): the remote's Guide key, or Menu on a remote without one
            KeyEvent.KEYCODE_GUIDE, KeyEvent.KEYCODE_MENU -> {
                LiveGuideActivity.open(this, channel.value); return true
            }
            else -> return super.onKeyDown(keyCode, event)
        }
        if (delta != 0) LiveTv.step(LiveTv.channels.value, channel.value, delta)?.let { channel.value = it.id; LiveTv.watching.value = it.id }
        banner.longValue = System.currentTimeMillis()
        return true
    }

    companion object {
        const val EXTRA = "channel"
        fun open(ctx: Context, id: String) = ctx.startActivity(Intent(ctx, LiveTvActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra(EXTRA, id))
    }
}

@Composable
private fun LiveScreen(id: String, bannerAt: Long) {
    val look = LocalLook.current
    val list by LiveTv.channels.collectAsState()
    LaunchedEffect(Unit) { LiveTv.load(force = list.isEmpty()) }
    val now = ticking(5_000L)
    val c = remember(list, id, now / 30_000) { LiveTv.at(list, now).firstOrNull { it.id == id } }
    var showing by remember { mutableStateOf(true) }
    LaunchedEffect(bannerAt) { showing = true; delay(5_000); showing = false }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        if (c != null && c.stream.isNotBlank() && !Demo.active) key(c.stream) { LivePlayer(c.stream, Modifier.fillMaxSize()) }
        else if (c != null) Column(Modifier.align(Alignment.Center), horizontalAlignment = Alignment.CenterHorizontally) {
            T(nowOf(c), 44, look.text, FontWeight.Medium)
            if (Demo.active) T(stringResource(R.string.live_demo), 20, look.sub, modifier = Modifier.padding(top = 12.dp))
        }
        AnimatedVisibility(showing && c != null, Modifier.align(Alignment.BottomStart).fillMaxWidth(),
            enter = fadeIn(tween(ReduceMotion.fade(200))), exit = fadeOut(tween(ReduceMotion.fade(400)))) {
            if (c != null) Banner(c, look, now)
        }
    }
}

@Composable
private fun Banner(c: LiveTv.Channel, look: Look, now: Long) {
    Column(Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .85f))))
        .padding(start = SAFE_X, end = SAFE_X, top = 60.dp, bottom = 36.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            c.number?.let { T(it.toString(), 22, look.onAccent, FontWeight.Medium,
                Modifier.clip(RoundedCornerShape(8.dp)).background(look.accent).padding(10.dp, 2.dp)) }
            if (c.number != null) Spacer(Modifier.width(12.dp))
            T(c.name, 22, look.sub)
        }
        Spacer(Modifier.height(8.dp))
        T(nowOf(c), 36, look.text, FontWeight.Medium)
        c.now?.let { p ->
            val more = LiveTv.detail(p, seasonEpisode(p))
            if (more.isNotBlank()) T(more, 20, look.sub)
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                T(clockAt(p.start), 16, look.sub)
                Box(Modifier.padding(horizontal = 12.dp).width(420.dp).height(4.dp).clip(RoundedCornerShape(50)).background(Color.White.copy(alpha = .2f))) {
                    Box(Modifier.fillMaxHeight().fillMaxWidth(LiveTv.progress(p, now)).background(look.accent))
                }
                T(clockAt(p.stop), 16, look.sub)
            }
        }
        c.next?.let { T(stringResource(R.string.live_next, clockAt(it.start), titleOf(it)), 18, look.sub, modifier = Modifier.padding(top = 8.dp)) }
        T(stringResource(R.string.live_keys), 15, look.sub.copy(alpha = .7f), modifier = Modifier.padding(top = 10.dp))
    }
}

/** A channel's stream (Tunarr's HLS, the antenna's MPEG-TS) in Media3's player, full screen; it tries again after a dropped stream. */
@androidx.annotation.OptIn(UnstableApi::class)
@Composable
private fun LivePlayer(url: String, modifier: Modifier) {
    val ctx = LocalContext.current
    var errors by remember(url) { mutableIntStateOf(0) }
    var ready by remember(url) { mutableStateOf(false) }
    var soundless by remember(url) { mutableStateOf(false) }
    val player = remember(url) {
        Players.logged(Players.builder(ctx).build()).apply {
            setAudioAttributes(androidx.media3.common.AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
            setMediaSource(Players.liveSource(ctx, url))
            addListener(object : Player.Listener {
                override fun onRenderedFirstFrame() { ready = true }
                override fun onPlayerError(error: PlaybackException) { errors++ }
                override fun onTracksChanged(tracks: androidx.media3.common.Tracks) {
                    soundless = Players.soundless(tracks.groups.map { it.type to it.isSupported })
                }
            })
            playWhenReady = true
            prepare()
        }
    }
    // A live stream that drops (Tunarr restarting, the network): back off and start again.
    LaunchedEffect(errors) { if (errors > 0) { delay(2000L * errors.coerceAtMost(5)); player.prepare() } }
    DisposableEffect(player) { onDispose { player.release() } }
    Box(modifier) {
        AndroidView(modifier = Modifier.fillMaxSize(), factory = { PlayerView(it).apply {
            useController = false
            keepScreenOn = true          // a channel on is somebody watching: no screensaver over it
            resizeMode = AspectRatioFrameLayout.RESIZE_MODE_FIT
            setShutterBackgroundColor(android.graphics.Color.BLACK)
            this.player = player
        } })
        if (!ready) T(stringResource(if (errors > 0) R.string.cameras_reconnecting else R.string.live_tuning), 20, Color.White.copy(alpha = .6f),
            modifier = Modifier.align(Alignment.Center))
        // a picture whose sound this TV can't play (TrueHD on a Tunarr channel, AC-4 on an
        // ATSC 3.0 station): say so, rather than leave a silence that looks like a fault
        if (ready && soundless) T(stringResource(R.string.live_no_sound), 18, Color.White.copy(alpha = .85f),
            modifier = Modifier.align(Alignment.TopCenter).padding(top = SAFE_Y).clip(RoundedCornerShape(50))
                .background(Color.Black.copy(alpha = .6f)).padding(18.dp, 8.dp))
    }
}
