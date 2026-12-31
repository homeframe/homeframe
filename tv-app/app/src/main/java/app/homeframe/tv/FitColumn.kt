package app.homeframe.tv

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp

/**
 * Which of a column's children are drawn when they don't all fit: [order] (indices into the
 * children, most important first) decides who gets the room, and a child is placed only when
 * it fits whole in what is left. The others stay composed but unplaced, so no focus lands on
 * them. Children are laid out top to bottom in their own order, right-aligned, [gap] apart;
 * an empty child (height 0) takes no gap. The first child in [order] is always placed.
 *
 * A plain Column squeezes whatever comes last instead: the home screen's alert chip under the
 * music mode card was left with a sliver of height, and its button's label was clipped to two
 * dots (office TV, 2026-11-27).
 */
object FitOrder {
    /** The indices to keep, in [order], given each child's natural height. Unit-tested. */
    fun keep(heights: List<Int>, order: List<Int>, max: Int, gap: Int): Set<Int> {
        if (max == Constraints.Infinity) return heights.indices.toSet()
        val kept = mutableSetOf<Int>()
        var left = max + gap
        for ((n, i) in order.withIndex()) {
            val h = heights.getOrNull(i) ?: continue
            if (h == 0) continue
            if (h + gap <= left || n == 0 && kept.isEmpty()) { kept += i; left -= h + gap }
        }
        return kept
    }

    /** The offset that keeps a child [measured] px tall in a slot [slot] px high (its height once
     *  held to the room) hanging from the slot's top: Compose centers one that is too tall. */
    fun topAligned(measured: Int, slot: Int): Int = ((measured - slot) / 2).coerceAtLeast(0)
}

@Composable
fun FitColumn(order: (count: Int) -> List<Int>, gap: Dp, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Layout(content, modifier) { measurables, c ->
        // Each child gets at most the column's room, so one that can give (a camera chip's picture,
        // AlertChip `fit`) ends above the rows under the column instead of running into them (#399).
        val room = Constraints(maxWidth = c.maxWidth, maxHeight = c.maxHeight)
        val ps = measurables.map { it.measure(room) }
        val g = gap.roundToPx()
        val kept = FitOrder.keep(ps.map { it.measuredHeight }, order(ps.size), c.maxHeight, g)
        val shown = ps.indices.filter { it in kept && ps[it].height > 0 }
        val w = (shown.maxOfOrNull { ps[it].width } ?: 0).coerceIn(c.minWidth, c.maxWidth)
        val h = (shown.sumOf { ps[it].height } + g * (shown.size - 1).coerceAtLeast(0)).coerceIn(c.minHeight, c.maxHeight)
        layout(w, h) {
            var y = 0
            // one that can't give and is still taller hangs down from its top, as it always did
            // (Compose would center it, over the cards above); Home draws this column over the rows
            for (i in shown) { ps[i].place(w - ps[i].width, y + FitOrder.topAligned(ps[i].measuredHeight, ps[i].height)); y += ps[i].height + g }
        }
    }
}
