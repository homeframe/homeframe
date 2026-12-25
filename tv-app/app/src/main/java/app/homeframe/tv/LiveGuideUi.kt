package app.homeframe.tv

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.tv.material3.*
import kotlinx.coroutines.delay
import java.time.Instant
import java.time.ZoneId

/**
 * The Live TV guide (#310): every source's channels as rows, a heading over each source where
 * there is more than one (the antenna first, then the house's own Tunarr channels, as the
 * server orders them: docs/LIVE-TV-API.md), the next three hours across in half hours. Tunarr's
 * programs come from the guide the server already read (GET /api/tv/live/guide); a channel it
 * doesn't cover shows its now and next from GET /api/tv/live. Read when it opens and
 * again every few minutes while it is open ([LiveTv.GUIDE_EVERY_MS]). The remote moves through
 * the grid; a line marks now; OK on a program plays its channel. Opened from the Guide card at
 * the start of the Live TV row, the Live TV tile in the apps row, and with the Guide or Menu key
 * while a channel plays.
 */
class LiveGuideActivity : ComponentActivity() {
    override fun attachBaseContext(base: Context) = super.attachBaseContext(AppLanguage.wrap(base))

    override fun onResume() { super.onResume(); window.decorView.post { A11yQuiet.apply(this) } }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val from = intent.getStringExtra(EXTRA).orEmpty()
        setContent {
            val b by Repo.bundle.collectAsState()
            val worn = rememberLook(b.config, b.world).media
            CompositionLocalProvider(LocalLook provides worn) {
                DesignCanvas { GuideScreen(from) { id -> LiveTvActivity.open(this, id); finish() } }
            }
        }
    }

    companion object {
        const val EXTRA = "channel"
        /** [from]: the channel playing, where the highlight starts. */
        fun open(ctx: Context, from: String = "") = ctx.startActivity(Intent(ctx, LiveGuideActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra(EXTRA, from))
    }
}

private fun clockAt(ms: Long): String = Fmt.time(Instant.ofEpochMilli(ms).atZone(ZoneId.systemDefault()))

private val CHANNEL_W = 250.dp
private val ROW_H = 76.dp

@Composable
private fun GuideScreen(from: String, play: (String) -> Unit) {
    val look = LocalLook.current
    val g by LiveTv.guide.collectAsState()
    val groups by LiveTv.groups.collectAsState()
    LaunchedEffect(Unit) {
        LiveTv.load(); LiveTv.loadGuide(force = true)
        while (true) { delay(LiveTv.GUIDE_EVERY_MS); LiveTv.load(force = true); LiveTv.loadGuide(force = true) }
    }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(30_000); now = System.currentTimeMillis() } }
    Column(Modifier.fillMaxSize().background(look.veil(.92f)).padding(horizontal = SAFE_X, vertical = SAFE_Y)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            T(stringResource(R.string.live_guide), 34, look.text, FontWeight.Medium)
            Spacer(Modifier.weight(1f))
            F(Fmt.clock(Instant.ofEpochMilli(now).atZone(ZoneId.systemDefault())), 30, look.sub)
        }
        Spacer(Modifier.height(14.dp))
        val guide = g
        val rows = remember(guide, groups) { guide?.let { LiveTv.rows(it, groups) }.orEmpty() }
        if (guide == null || rows.isEmpty()) {
            T(stringResource(if (guide == null) R.string.live_tuning else R.string.live_nothing), 22, look.sub)
            return@Column
        }
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val gridW = maxWidth - CHANNEL_W
            val marks = LiveTv.halfHours(guide)
            Column {
                // the half hours across the top
                Row(Modifier.padding(start = CHANNEL_W).height(34.dp)) {
                    Box(Modifier.width(gridW)) {
                        for (m in marks) {
                            val (x, _) = LiveTv.span(guide, LiveTv.Program("", "", start = m, stop = m + 1))
                            T(clockAt(m), 17, look.sub, modifier = Modifier.offset(x = gridW * x + 8.dp))
                        }
                    }
                }
                val first = remember(guide) { FocusRequester() }
                val startRow = rows[rows.indexOfFirst { it.channel.id == from }.coerceAtLeast(0)]
                val sections = remember(rows) { LiveTv.sections(rows) }
                Box {
                    LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        for ((source, run) in sections) {
                            if (sections.size > 1) item(key = "\u0000$source") {
                                T(stringResource(if (source == LiveTv.ANTENNA) R.string.live_group_antenna else R.string.live_group_home),
                                    18, look.sub, FontWeight.Medium, Modifier.padding(top = 10.dp, bottom = 2.dp))
                            }
                            items(run, key = { it.channel.id }) { row ->
                                GuideRowView(row, guide, look, now, gridW,
                                    if (row === startRow) first else null) { play(row.channel.id) }
                            }
                        }
                    }
                    // now, as a line down the grid
                    val (nowX, _) = LiveTv.span(guide, LiveTv.Program("", "", start = now, stop = now + 1))
                    if (now in guide.start until guide.end)
                        Box(Modifier.padding(start = CHANNEL_W).offset(x = gridW * nowX).width(2.dp).fillMaxHeight().background(look.accent.copy(alpha = .75f)))
                }
                LaunchedEffect(guide) { delay(80); runCatching { first.requestFocus() } }
            }
        }
    }
}

@Composable
private fun GuideRowView(row: LiveTv.GuideRow, g: LiveTv.Guide, look: Look, now: Long, gridW: androidx.compose.ui.unit.Dp,
                         focus: FocusRequester?, onPlay: () -> Unit) {
    val c = row.channel
    Row(Modifier.height(ROW_H), verticalAlignment = Alignment.CenterVertically) {
        Row(Modifier.width(CHANNEL_W).padding(end = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            c.number?.let { T(it.toString(), 16, look.onAccent, FontWeight.Medium,
                Modifier.clip(RoundedCornerShape(6.dp)).background(look.accent).padding(8.dp, 1.dp)) }
            if (c.number != null) Spacer(Modifier.width(10.dp))
            T(c.name, 18, look.text)
        }
        Box(Modifier.width(gridW).fillMaxHeight()) {
            // the program on now takes the first focus of its row: the one most likely wanted
            val onNow = row.programs.indexOfFirst { now in it.start until it.stop }.let { if (it < 0) 0 else it }
            row.programs.forEachIndexed { i, p ->
                val (x, w) = LiveTv.span(g, p)
                if (w <= 0f) return@forEachIndexed
                val live = now in p.start until p.stop
                Surface(onClick = onPlay,
                    modifier = Modifier.offset(x = gridW * x).width((gridW * w - 4.dp).coerceAtLeast(8.dp)).fillMaxHeight()
                        .then(if (focus != null && i == onNow) Modifier.focusRequester(focus) else Modifier),
                    shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(8.dp)),
                    colors = ClickableSurfaceDefaults.colors(
                        containerColor = if (live) look.text.copy(alpha = .16f) else look.text.copy(alpha = .07f),
                        focusedContainerColor = look.cardFocused),
                    border = ClickableSurfaceDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent), shape = RoundedCornerShape(8.dp))),
                    scale = ClickableSurfaceDefaults.scale(focusedScale = 1f, pressedScale = PRESSED)) {
                    Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
                        T(guideTitle(p), 17, look.text, if (live) FontWeight.Medium else FontWeight.Normal)
                        T(clockAt(p.start) + " – " + clockAt(p.stop), 14, look.sub)
                    }
                }
            }
            // an antenna station with no guide: its network, not "nothing on" (docs/LIVE-TV-API.md)
            // still a place to land and press OK: the channel plays without a guide
            if (row.programs.isEmpty()) Surface(onClick = onPlay,
                modifier = Modifier.width(gridW - 4.dp).fillMaxHeight().then(if (focus != null) Modifier.focusRequester(focus) else Modifier),
                shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(8.dp)),
                colors = ClickableSurfaceDefaults.colors(containerColor = look.text.copy(alpha = .07f), focusedContainerColor = look.cardFocused),
                border = ClickableSurfaceDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent), shape = RoundedCornerShape(8.dp))),
                scale = ClickableSurfaceDefaults.scale(focusedScale = 1f, pressedScale = PRESSED)) {
                T(c.affiliate.ifBlank { stringResource(R.string.live_nothing) }, 16, look.sub,
                    modifier = Modifier.align(Alignment.CenterStart).padding(start = 10.dp))
            }
        }
    }
}

@Composable
private fun guideTitle(p: LiveTv.Program): String = when {
    p.title.isNotBlank() -> p.title
    p.kind == "flex" -> stringResource(R.string.live_break)
    else -> stringResource(R.string.live_nothing)
}

/** The Live TV row's first card: the guide. */
@Composable
fun GuideCard(look: Look, modifier: Modifier) {
    val ctx = LocalContext.current
    Card(onClick = { LiveGuideActivity.open(ctx) }, modifier = modifier.width(150.dp).height(108.dp),
        shape = CardDefaults.shape(RoundedCornerShape(12.dp)),
        scale = CardDefaults.scale(focusedScale = 1.06f, pressedScale = 1.06f * PRESSED),
        border = CardDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent))),
        colors = CardDefaults.colors(containerColor = look.glassFill, focusedContainerColor = look.cardFocused)) {
        Column(Modifier.fillMaxSize().padding(14.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
            // three bars of a grid, drawn: no icon font needed
            for (wide in listOf(.9f, .6f, .75f)) {
                Box(Modifier.fillMaxWidth(wide).height(6.dp).clip(RoundedCornerShape(50)).background(look.text.copy(alpha = .5f)))
                Spacer(Modifier.height(5.dp))
            }
            Spacer(Modifier.height(4.dp))
            T(stringResource(R.string.live_guide), 18, look.text, FontWeight.Medium)
        }
    }
}

