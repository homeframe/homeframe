package app.homeframe.tv

/**
 * Pages of a row of tiles (#302), as a board's row pages on the wall screens
 * (frontend/src/pages/window-pages.js): at most [PER_PAGE] tiles a page, ◀ ▶ past the end of
 * the page turn it, small dots say which page this is, and the first page is the calm one,
 * where the row starts and goes back to [RETURN_MS] after the last press or when Home is left.
 * A row that fits one page is drawn as before. Without Compose, so it can be tested.
 */
object TilePages {
    /** A board's row (frontend/src/core/arrange.js `WALL_ROW`). */
    const val PER_PAGE = 6
    /** How long a page past the first stays without a press (window-pages.js `PAGE_RETURN_MS`). */
    const val RETURN_MS = 60_000L

    /** How many pages [count] tiles make: one at least. */
    fun count(count: Int, per: Int = PER_PAGE): Int = maxOf(1, (count + per - 1) / per.coerceAtLeast(1))

    /** The tiles of [page] (kept in range). */
    fun <T> slice(items: List<T>, page: Int, per: Int = PER_PAGE): List<T> {
        val p = page.coerceIn(0, count(items.size, per) - 1)
        return items.drop(p * per).take(per)
    }

    /** A place in the row: its page, and the tile on that page. */
    data class Spot(val page: Int, val index: Int)

    /**
     * Where a step of [dir] (+1 the next tile in reading order, -1 the one before) from [at]
     * goes when it turns the page: past the last tile of a page onto the next page's first,
     * before the first onto the previous page's last. Null when the step stays on the page
     * (the focus moves as it always did) or leaves the row (past the last page, before the first).
     */
    fun turn(at: Spot, dir: Int, count: Int, per: Int = PER_PAGE): Spot? {
        val pages = count(count, per)
        if (pages < 2) return null
        val onPage = slice(List(count) { it }, at.page, per).size
        return when {
            dir > 0 && at.index >= onPage - 1 && at.page < pages - 1 -> Spot(at.page + 1, 0)
            dir < 0 && at.index <= 0 && at.page > 0 -> Spot(at.page - 1, slice(List(count) { it }, at.page - 1, per).size - 1)
            else -> null
        }
    }
}
