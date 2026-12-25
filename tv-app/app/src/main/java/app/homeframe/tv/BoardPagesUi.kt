package app.homeframe.tv

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.tv.material3.*
import kotlinx.coroutines.delay

/**
 * The room board's named pages on the TV (#309): Home, Cameras, Kids, as the wall's rail or
 * tabs (#305; frontend window-pages.js, the phone's tabs). The server sends the pages of the
 * board the TV's room shows, each with the tiles a TV can press (backend tv/board_pages.py).
 * Without Compose, so it can be tested.
 */
object BoardPages {
    /** Only a board of two pages or more has pages to switch between. */
    fun shown(pages: List<BoardPage>): Boolean = pages.size >= 2

    /** The page at [at] (kept in range), and its tiles as the controls row draws them. */
    fun page(pages: List<BoardPage>, at: Int): BoardPage? = pages.getOrNull(at.coerceIn(0, (pages.size - 1).coerceAtLeast(0)))

    fun ids(page: BoardPage?): List<String> = page?.tiles?.map { it.entity }?.filter { it.isNotBlank() }?.distinct().orEmpty()

    fun labels(page: BoardPage?): Map<String, String> = page?.tiles?.filter { it.label.isNotBlank() }?.associate { it.entity to it.label }.orEmpty()
}

/**
 * A line of page names over the home rows, the one shown lit; OK on one shows its tiles beside
 * them (the room's controls, [ControlTiles]). The first page is the calm one, as on the walls: the row goes back
 * to it [TilePages.RETURN_MS] after a page was picked, and when Home is left.
 */
@Composable
fun PagesRow(pages: List<BoardPage>, look: Look, states: Map<String, EntityState>) {
    var at by remember { mutableIntStateOf(0) }
    var pickedAt by remember { mutableLongStateOf(0L) }
    val visible by Repo.homeVisible.collectAsState()
    LaunchedEffect(visible) { if (!visible) at = 0 }
    LaunchedEffect(at, pickedAt) {
        if (at == 0) return@LaunchedEffect
        delay(TilePages.RETURN_MS)
        at = 0
    }
    val on = at.coerceIn(0, pages.size - 1)
    // Up from the tab row under it lands on the lit page (HomeFocus.aboveTabs)
    SideEffect { HomeFocus.pagesAt = on }
    DisposableEffect(Unit) { onDispose { HomeFocus.pagesAt = null } }
    val page = BoardPages.page(pages, on)
    val ids = BoardPages.ids(page)
    // one line: the page names, then the picked page's tiles beside them
    Row(Modifier.padding(bottom = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            pages.forEachIndexed { i, p ->
                val lit = i == on
                Surface(onClick = { at = i; pickedAt = System.currentTimeMillis() },
                    modifier = Modifier.homeFocus("page:$i"),
                    shape = ClickableSurfaceDefaults.shape(RoundedCornerShape(50)),
                    colors = ClickableSurfaceDefaults.colors(
                        containerColor = if (lit) look.accent else look.glassFill,
                        focusedContainerColor = if (lit) look.accent else look.cardFocused),
                    border = ClickableSurfaceDefaults.border(
                        border = Border(BorderStroke(1.dp, look.glassEdge), shape = RoundedCornerShape(50)),
                        focusedBorder = Border(BorderStroke(look.ring(2.dp), look.text), shape = RoundedCornerShape(50))),
                    scale = ClickableSurfaceDefaults.scale(focusedScale = 1.06f, pressedScale = 1.06f * PRESSED)) {
                    T(p.name, 17, if (lit) look.onAccent else look.text, if (lit) FontWeight.Medium else FontWeight.Normal,
                        Modifier.padding(horizontal = 18.dp, vertical = 7.dp))
                }
            }
        }
        Spacer(Modifier.width(24.dp))
        // keyed by the page: a new page starts on its own first tiles
        Column(Modifier.weight(1f)) {
            key(on) {
                if (ids.isEmpty()) T(stringResource(R.string.pages_empty), 16, look.sub, modifier = Modifier.padding(start = 6.dp))
                else ControlTiles(ids, look, states, BoardPages.labels(page))
            }
        }
    }
}

/**
 * The order of the home screen's rows (#310): the TV's `home_rows`, top first. Each row once;
 * a row it leaves out, or one this app does not know, keeps the usual place after them.
 */
object HomeRows {
    const val PLEX = "plex"
    const val LIVE = "live_tv"
    const val APPS = "apps"
    val USUAL = listOf(PLEX, LIVE, APPS)

    fun order(picked: List<String>): List<String> {
        val known = picked.filter { it in USUAL }.distinct()
        return known + USUAL.filter { it !in known }
    }
}
