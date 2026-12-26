package app.homeframe.tv

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.*
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.*
import kotlinx.coroutines.launch

/**
 * The house guide (its data: Guide.kt): the house's own pages, opened by Home's Guide button or
 * the server (`show_guide`, "water leaks" when a leak sensor gets wet). Drawn over Home like the
 * lists page; Back returns home.
 *
 * Remote: Up and Down walk the pages on the start side and OK opens one. Across from them is the
 * open page, one stop: there Up and Down scroll it, and Down at its end reaches the buttons for
 * the pages it links to. A page the server asked for has the highlight, ready to scroll.
 */
@OptIn(ExperimentalComposeUiApi::class)
@Composable
fun GuideScreen(look: Look) {
    var pages by remember { mutableStateOf<List<GuideEntry>?>(null) }
    // how often the guide was read: 0 while it is being opened
    var reads by remember { mutableIntStateOf(0) }
    var chosen by remember { mutableStateOf<String?>(null) }
    var page by remember { mutableStateOf<GuidePage?>(null) }
    var reading by remember { mutableStateOf(true) }
    // the highlight goes to the page once it is read: it was asked for, or a link opened it
    var toPage by remember { mutableStateOf(false) }
    // the last read opened a page by name, so its tab doesn't take the highlight
    var named by remember { mutableStateOf(false) }
    val tab = remember { FocusRequester() }
    val text = remember { FocusRequester() }
    val tabs = rememberLazyListState()
    val asked by Guide.asked.collectAsState()
    LaunchedEffect(asked) {
        val read = Guide.entries(HubAsk.ask("tv_guide"))
        val found = Guide.find(read.orEmpty(), Guide.wanted)
        Guide.wanted = null
        named = found != null
        toPage = named
        pages = read
        chosen = (found ?: read.orEmpty().firstOrNull())?.id
        reads++
    }
    LaunchedEffect(chosen, reads) {
        val id = chosen ?: return@LaunchedEffect
        if (page?.id != id) { page = null; reading = true }
        val read = Guide.page(HubAsk.ask("tv_guide_page", mapOf("page" to id)))
        // a second look that failed keeps what is on screen
        if (read != null || page?.id != id) page = read
        reading = false
    }
    Column(Modifier.fillMaxSize().background(look.veil(.6f)).padding(horizontal = SAFE_X, vertical = SAFE_Y)) {
        T(stringResource(R.string.guide_title), 34, look.text, FontWeight.Medium)
        Spacer(Modifier.height(20.dp))
        val all = pages
        when {
            // nothing to press: the words hold the highlight, as the lists page does
            reads == 0 -> T(stringResource(R.string.guide_loading), 24, look.sub, modifier = Modifier.focusRequester(tab).focusable())
            all == null -> T(stringResource(R.string.guide_unavailable), 24, look.sub, modifier = Modifier.focusRequester(tab).focusable())
            all.isEmpty() -> T(stringResource(R.string.guide_none), 24, look.sub, modifier = Modifier.focusRequester(tab).focusable())
            else -> Row(Modifier.fillMaxSize()) {
                LazyColumn(state = tabs, modifier = Modifier.width(300.dp).fillMaxHeight()) {
                    items(all, key = { it.id }) { e ->
                        GuideTab(e, look, selected = e.id == chosen,
                            modifier = (if (e.id == chosen) Modifier.focusRequester(tab) else Modifier)
                                .focusProperties { end = text }) { toPage = false; chosen = e.id }
                    }
                }
                Spacer(Modifier.width(28.dp))
                Column(Modifier.weight(1f).fillMaxHeight()) {
                    GuideText(page, reading, look, text, back = tab, modifier = Modifier.weight(1f))
                    val links = page?.links.orEmpty()
                    if (links.isNotEmpty()) LazyRow(Modifier.padding(top = 14.dp)) {
                        items(links, key = { it.page }) { l ->
                            GuideButton(l.label, look, Modifier.focusProperties { up = text }) { toPage = true; chosen = l.page }
                        }
                    }
                }
            }
        }
    }
    LaunchedEffect(reads) {
        withFrameNanos { }
        // a page far down the list: its tab has to be drawn before it can take the highlight
        val at = pages.orEmpty().indexOfFirst { it.id == chosen }
        if (at >= 0) { tabs.scrollToItem(at); withFrameNanos { } }
        if (!named) runCatching { tab.requestFocus() }
    }
    LaunchedEffect(toPage, chosen, page) {
        if (!toPage || chosen == null) return@LaunchedEffect
        // the page has to be drawn before it can take the highlight
        for (frame in 1..FOCUS_FRAMES) {
            withFrameNanos { }
            if (runCatching { text.requestFocus() }.isSuccess) break
        }
        if (page?.id == chosen) toPage = false
    }
}

/** The open page: one stop for the highlight, scrolled by Up and Down. */
@Composable
private fun GuideText(page: GuidePage?, reading: Boolean, look: Look, focus: FocusRequester, back: FocusRequester, modifier: Modifier) {
    val list = key(page?.id) { rememberLazyListState() }
    val scope = rememberCoroutineScope()
    var focused by remember { mutableStateOf(false) }
    val shape = RoundedCornerShape(look.r(20))
    LazyColumn(state = list, modifier = modifier.fillMaxWidth().glass(look)
        .border(look.ring(2.dp), if (focused) look.accent else Color.Transparent, shape)
        .focusRequester(focus).focusProperties { start = back }.onFocusChanged { focused = it.isFocused }
        .onPreviewKeyEvent { e ->
            val step = when (e.key) { Key.DirectionDown -> 1; Key.DirectionUp -> -1; else -> 0 }
            // at the end, Down goes on to the links; at the top there is nothing above
            if (step == 0 || (step > 0 && !list.canScrollForward)) return@onPreviewKeyEvent false
            if (e.type == KeyEventType.KeyDown) scope.launch { list.animateScrollBy(step * SCROLL_STEP) }
            true
        }.focusable(), contentPadding = PaddingValues(horizontal = 28.dp, vertical = 20.dp)) {
        when {
            page != null -> {
                item { T(page.title, 32, look.text, FontWeight.Medium, Modifier.padding(bottom = 10.dp), maxLines = 3) }
                // a page often repeats its title as its first heading
                val blocks = page.blocks.let { b -> if (b.firstOrNull()?.let { it.kind == "heading" && it.words == page.title } == true) b.drop(1) else b }
                items(blocks) { GuideBlockText(it, look) }
            }
            reading -> item { T(stringResource(R.string.guide_loading), 22, look.sub) }
            else -> item { T(stringResource(R.string.guide_page_unavailable), 22, look.sub, maxLines = 3) }
        }
    }
}

private const val SCROLL_STEP = 320f
private const val FOCUS_FRAMES = 10
private val GuideBlock.words get() = runs.joinToString("") { it.text }

@Composable
private fun GuideBlockText(b: GuideBlock, look: Look) = when (b.kind) {
    "heading" -> Runs(b, if (b.level <= 1) 28 else if (b.level == 2) 26 else 23, look, FontWeight.Medium, Modifier.padding(top = 16.dp, bottom = 4.dp))
    "item" -> Row(Modifier.padding(start = (b.depth * 28).dp, top = 4.dp, bottom = 4.dp)) {
        T(b.mark, 22, look.accent, modifier = Modifier.widthIn(min = 32.dp))
        Runs(b, 22, look, FontWeight.Normal, Modifier.weight(1f))
    }
    else -> Runs(b, 22, look, FontWeight.Normal, Modifier.padding(vertical = 7.dp))
}

@Composable
private fun Runs(b: GuideBlock, size: Int, look: Look, weight: FontWeight, modifier: Modifier) = Text(
    buildAnnotatedString {
        for (r in b.runs) if (r.bold) withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(r.text) } else append(r.text)
    }, modifier, style = TextStyle(fontFamily = look.font, fontSize = size.sp, lineHeight = (size * 1.35f).sp, fontWeight = weight, color = look.text))

@Composable
private fun GuideTab(e: GuideEntry, look: Look, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = modifier.fillMaxWidth().padding(vertical = 3.dp).spokenTab(selected),
        shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(12.dp)),
        colors = ClickableSurfaceDefaults.colors(containerColor = if (selected) look.surface.copy(alpha = .3f) else Color.Transparent,
            focusedContainerColor = look.surface.copy(alpha = .45f)),
        border = ClickableSurfaceDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent))),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.02f, pressedScale = 1.02f * PRESSED)) {
        T(e.title, 22, look.text, if (selected) FontWeight.Medium else FontWeight.Normal,
            Modifier.padding(start = (18 + e.depth.coerceIn(0, 3) * 18).dp, top = 12.dp, end = 18.dp, bottom = 12.dp), maxLines = 2)
    }
}

@Composable
private fun GuideButton(label: String, look: Look, modifier: Modifier, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = modifier.padding(4.dp, 4.dp, 10.dp, 4.dp).spokenButton(),
        shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(12.dp)),
        colors = ClickableSurfaceDefaults.colors(containerColor = look.surface.copy(alpha = .2f), focusedContainerColor = look.surface.copy(alpha = .45f)),
        border = ClickableSurfaceDefaults.border(focusedBorder = Border(BorderStroke(look.ring(2.dp), look.accent))),
        scale = ClickableSurfaceDefaults.scale(focusedScale = 1.04f, pressedScale = 1.04f * PRESSED)) {
        T(label, 20, look.text, modifier = Modifier.padding(18.dp, 10.dp))
    }
}
