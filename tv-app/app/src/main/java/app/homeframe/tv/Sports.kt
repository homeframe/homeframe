package app.homeframe.tv

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import okhttp3.OkHttpClient
import okhttp3.Request
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.util.concurrent.TimeUnit

/** A followed team's game today, as the server sends it (backend sports/tv.py `today`). */
@Serializable
data class SportsScore(val team: String = "", val opponent: String = "")

@Serializable
data class SportsGame(
    val key: String = "",
    val team: String = "",
    val opponent: String = "",
    val home: Boolean = false,
    /** pre, in or post. */
    val state: String = "",
    val score: SportsScore? = null,
    /** ESPN's short line while it is on: "12:34 - 2nd", "63'". */
    val status: String? = null,
    val start: String = "",
    val time_known: Boolean = true,
    val network: String? = null,
    /** A playoff game's round: "Wild Card". */
    val round: String? = null,
)

@Serializable
data class SportsToday(val teams: List<SportsGame> = emptyList(), val ask_again: Int = 300, val zone: String? = null)

/**
 * Sports on the home screen (#311): a quiet line in the info card for each followed team that
 * is on now or plays today, from the server's one poller (GET /api/sports/tv, the same answer
 * the boards' Sports tile draws). Read while the home screen shows, again when the server says
 * (every 30 seconds while a game is on, every few minutes otherwise); nothing at all with no
 * team followed or the feature off (the server says no teams).
 */
object Sports {
    val today = MutableStateFlow(SportsToday())
    private val http = OkHttpClient.Builder().callTimeout(10, TimeUnit.SECONDS).addInterceptor(DemoNet).build()

    fun parse(body: String?): SportsToday? =
        runCatching { json.decodeFromString(SportsToday.serializer(), body ?: return null) }.getOrNull()

    /** How long until the next read, in seconds: what the server asked, within reason. */
    fun waitSeconds(a: SportsToday?): Long = (a?.ask_again ?: 300).toLong().coerceIn(15, 900)

    private fun zone(name: String?): ZoneId =
        name?.let { runCatching { ZoneId.of(it) }.getOrNull() } ?: ZoneId.systemDefault()

    /** "Patriots at NYJ 17–10 · 8:12 - 3rd", "Patriots at NYJ · 10:00 AM · CBS", "Patriots at NYJ: final, 24–17". */
    fun line(g: SportsGame, zoneName: String?, w: Say = Words.say, time: (ZonedDateTime) -> String = { Fmt.time(it) }): InfoPanel.Line? {
        if (g.team.isBlank()) return null
        val who = if (g.opponent.isBlank()) g.team
            else w.s(if (g.home) R.string.sports_vs else R.string.sports_at, g.team, g.opponent)
        val score = g.score?.let { w.s(R.string.sports_score, it.team, it.opponent) }
        return when (g.state) {
            "in" -> InfoPanel.Line(
                listOfNotNull(who + (score?.let { " $it" } ?: ""), g.status?.takeIf { it.isNotBlank() }).joinToString(" · "),
                icon = "●")
            "post" -> InfoPanel.Line(if (score == null) w.s(R.string.sports_final_plain, who) else w.s(R.string.sports_final, who, score), icon = "◇")
            "pre" -> {
                val at = runCatching { OffsetDateTime.parse(g.start).atZoneSameInstant(zone(zoneName)) }.getOrNull()
                val clock = if (!g.time_known || at == null) w.s(R.string.sports_tbd) else time(at)
                val rest = listOfNotNull(g.round?.takeIf { it.isNotBlank() }, clock, g.network?.takeIf { it.isNotBlank() })
                InfoPanel.Line(who + " · " + rest.joinToString(" · "), icon = "◇")
            }
            else -> null
        }
    }

    fun lines(a: SportsToday, w: Say = Words.say): List<InfoPanel.Line> = a.teams.mapNotNull { line(it, a.zone, w) }

    suspend fun read(): SportsToday? = withContext(Dispatchers.IO) {
        runCatching {
            val req = Request.Builder().url(Prefs.hubUrl + "/api/sports/tv").header("x-device-token", Prefs.tvToken).build()
            http.newCall(req).execute().use { r -> if (r.isSuccessful) parse(r.body?.string()) else null }
        }.getOrNull()
    }
}

/** The info card's sports lines, read again while the card is on the screen. */
@Composable
fun sportsLines(): List<InfoPanel.Line> {
    val now by Sports.today.collectAsState()
    LaunchedEffect(Unit) {
        while (isActive) {
            val read = Sports.read()
            if (read != null) Sports.today.value = read
            delay(Sports.waitSeconds(read ?: Sports.today.value) * 1000)
        }
    }
    return Sports.lines(now)
}
