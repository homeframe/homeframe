package app.homeframe.tv

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull
import okhttp3.OkHttpClient

/**
 * Live TV (#310): Tunarr's channels, as the server reads them for every TV (GET /api/tv/live,
 * backend tunarr/service.py), with what is on now and next. The home screen's Live TV row
 * draws them; LiveTvActivity plays one full screen, straight from Tunarr's HLS stream.
 * Nothing streams until a channel is opened: the row costs Tunarr nothing.
 */
object LiveTv {
    data class Program(val kind: String, val title: String, val subtitle: String = "", val season: Int? = null,
                       val episode: Int? = null, val year: Int? = null, val start: Long, val stop: Long)

    data class Channel(val id: String, val number: Int?, val name: String, val now: Program?, val next: Program?,
                       val stream: String = "")

    val channels = MutableStateFlow<List<Channel>>(emptyList())
    private val http = OkHttpClient.Builder().addInterceptor(DemoNet).callTimeout(java.time.Duration.ofSeconds(8)).build()
    @Volatile private var loadedAt = 0L

    private fun JsonObject.s(k: String) = (this[k] as? kotlinx.serialization.json.JsonPrimitive)?.contentOrNull
    private fun JsonObject.n(k: String) = (this[k] as? kotlinx.serialization.json.JsonPrimitive)?.longOrNull

    private fun program(o: JsonObject?): Program? {
        o ?: return null
        val start = o.n("start") ?: return null
        val stop = o.n("stop") ?: return null
        return Program(o.s("kind").orEmpty(), o.s("title").orEmpty(), o.s("subtitle").orEmpty(), o.n("season")?.toInt(),
            o.n("episode")?.toInt(), o.n("year")?.toInt(), start, stop)
    }

    /** The server's answer as channels; an answer that is not one is no channels. */
    fun parse(body: String): List<Channel> = runCatching {
        val top = json.parseToJsonElement(body).jsonObject
        top["channels"]?.jsonArray.orEmpty().mapNotNull { e ->
            val o = e as? JsonObject ?: return@mapNotNull null
            val id = o.s("id") ?: return@mapNotNull null
            Channel(id, o.n("number")?.toInt(), o.s("name") ?: id, program(o["now"] as? JsonObject),
                program(o["next"] as? JsonObject), o.s("stream").orEmpty())
        }
    }.getOrDefault(emptyList())

    /** How far through [p] it is at [now], 0..1. */
    fun progress(p: Program?, now: Long): Float {
        if (p == null || p.stop <= p.start) return 0f
        return ((now - p.start).toFloat() / (p.stop - p.start)).coerceIn(0f, 1f)
    }

    /** The channel [delta] places from [id] (up: +1), wrapping round, as a TV's channel keys do. */
    fun step(list: List<Channel>, id: String, delta: Int): Channel? {
        if (list.isEmpty()) return null
        val at = list.indexOfFirst { it.id == id }.coerceAtLeast(0)
        return list[((at + delta) % list.size + list.size) % list.size]
    }

    /** Each channel as it is at [now]: a program that ended moves "next" up, until the next read. */
    fun at(list: List<Channel>, now: Long): List<Channel> = list.map { c ->
        val on = c.now
        if (on != null && now >= on.stop && c.next != null) c.copy(now = c.next, next = null) else c
    }

    /** When the row should read again: a minute, or just after the first program on now ends. */
    fun nextRead(list: List<Channel>, now: Long): Long {
        val ends = list.mapNotNull { it.now?.stop }.filter { it > now }.minOrNull()
        val wait = if (ends == null) 60_000L else minOf(60_000L, ends - now + 2_000L)
        return wait.coerceAtLeast(5_000L)
    }

    /** "S2 · E3 · The Long Tide" ([se]: the season and episode in the TV's words), else the year. */
    fun detail(p: Program, se: String?): String = buildList {
        if (!se.isNullOrBlank()) add(se)
        if (p.subtitle.isNotBlank()) add(p.subtitle)
        else if (se.isNullOrBlank()) p.year?.let { add(it.toString()) }
    }.joinToString(" · ")

    suspend fun load(force: Boolean = false) = withContext(Dispatchers.IO) {
        if (!force && System.currentTimeMillis() - loadedAt < 20_000) return@withContext
        runCatching {
            val body = http.newCall(PlexSource.request("/api/tv/live")).execute().use { if (it.isSuccessful) it.body?.string() else null }
                ?: return@runCatching
            channels.value = parse(body)
            loadedAt = System.currentTimeMillis()
        }
    }
}
