package app.homeframe.tablet

import android.app.AlertDialog
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import java.net.InetAddress

/**
 * Home or away from this phone (#400, docs/APP-MODE.md "Home and away"; the server's half is
 * backend panels/phone_where.py). Off until its person turns it on here.
 *
 * It asks for **no location permission**: home is the home network, where the house's own
 * address answers over Wi-Fi. The checks the app makes anyway ([Personal.poll]) say which
 * address answered, so nothing wakes the phone for this. The server is told one word,
 * `home` or `away`, when it changes.
 */
object WherePolicy {
    const val HOME = "home"
    const val AWAY = "away"
    /** On Wi-Fi the home address must be missed this often in a row: one slow answer is not leaving. */
    const val MISSES = 2

    /** What one check saw. */
    data class Look(
        /** On Wi-Fi or a cable, not mobile data. */
        val wifi: Boolean,
        /** A VPN is on: the home address may answer from anywhere. */
        val vpn: Boolean,
        /** The house's home address is known to be one on a home network. */
        val homeKnown: Boolean,
        /** It answered, from an address on this network. */
        val homeAnswered: Boolean,
        /** The server answered some other way: the house's address away from home. */
        val elsewhere: Boolean,
    )

    /** Home, away, or null (can't tell: what was said last stands); and the misses so far. */
    fun decide(look: Look, misses: Int): Pair<String?, Int> = when {
        look.vpn || !look.homeKnown -> null to 0
        look.homeAnswered -> (if (look.wifi) HOME else null) to 0
        !look.elsewhere -> null to misses
        !look.wifi -> AWAY to 0
        misses + 1 >= MISSES -> AWAY to MISSES
        else -> null to misses + 1
    }

    /** An address of a home network (RFC 1918, link-local, IPv6 unique local); not a VPN's 100.64/10. */
    fun isHomeAddress(address: InetAddress): Boolean {
        val b = address.address
        if (b.size == 16) return address.isLinkLocalAddress || (b[0].toInt() and 0xFE) == 0xFC
        return address.isSiteLocalAddress || address.isLinkLocalAddress
    }

    /** A name only a home network gives (`server`, `server.local`): local even where it has no address. */
    fun isHomeName(host: String): Boolean {
        val h = host.trim().lowercase().trimEnd('.')
        if (h.isEmpty() || h.contains(':') || h.all { it.isDigit() || it == '.' }) return false
        return '.' !in h || listOf(".local", ".lan", ".home", ".internal", ".home.arpa").any { h.endsWith(it) }
    }

    /** What the server's `where` means for a phone that has it on: false tells it to stop. */
    fun stillOn(answer: JsonObject?): Boolean = answer?.obj("where")?.bool("on") != false

    const val SILENCE = "window.__homeframeWhere=null;"

    /** The script that tells the board's page (frontend core/native.js `appWhere`), or null. */
    fun script(on: Boolean, said: String): String? = if (!on || (said != HOME && said != AWAY)) null else
        "window.__homeframeWhere='$said';window.dispatchEvent(new Event('homeframe:where'));"
}

/** The Android half: what network this is, what was said, and the calls. */
object PhoneWhere {
    /** Home Assistant says it for this person, as the server last answered. */
    @Volatile var byHomeAssistant = false; private set
    /** Goes up each time it is turned on or off here: an answer from before that is old. */
    @Volatile private var turns = 0
    fun turn(): Int = turns

    private fun host(url: String): String = runCatching { java.net.URI(url.trim()).host }.getOrNull().orEmpty().trim('[', ']')

    private fun network(ctx: Context): Pair<Boolean, Boolean> {
        val cm = ctx.getSystemService(ConnectivityManager::class.java) ?: return false to false
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false to false
        val wifi = caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
        return wifi to (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) || !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN))
    }

    /** Whether a check should try the home address first: only where it could answer. */
    fun wantsHomeFirst(ctx: Context): Boolean = Prefs.whereOn && network(ctx).first

    private suspend fun look(ctx: Context, base: String): WherePolicy.Look = withContext(Dispatchers.IO) {
        val (wifi, vpn) = network(ctx)
        val home = Prefs.serverUrl.trimEnd('/')
        val name = host(home)
        val local = runCatching { InetAddress.getAllByName(name).all(WherePolicy::isHomeAddress) }.getOrDefault(false)
        // A name that was the home network's once (and elsewhere is the public address) is known.
        if (local) Prefs.whereHome = home
        val answered = base.trimEnd('/') == home
        WherePolicy.Look(wifi, vpn, local || WherePolicy.isHomeName(name) || Prefs.whereHome == home,
            homeAnswered = answered && local, elsewhere = !(answered && local))
    }

    /**
     * After a check that [client] (at [base]) answered. True when the server holds something
     * new, so what the check brought is already old. [turn]: as it was when the check began.
     */
    suspend fun afterPoll(ctx: Context, client: AgentClient, base: String, answer: JsonObject?, turn: Int): Boolean {
        if (turn != turns) return false
        if (Prefs.whereOffWaiting) {
            if (client.where(on = false).first == 200) Prefs.whereOffWaiting = false
            return false
        }
        if (!Prefs.whereOn) return false
        if (!WherePolicy.stillOn(answer)) {
            // Another phone of theirs says it now, or Home Assistant does.
            forget()
            return false
        }
        return say(ctx, client, base)
    }

    private suspend fun say(ctx: Context, client: AgentClient, base: String): Boolean {
        val (state, misses) = WherePolicy.decide(look(ctx, base), Prefs.whereMisses)
        Prefs.whereMisses = misses
        if (state == null || state == Prefs.whereSaid) return false
        val turn = turns
        val (code, said) = client.where(state = state)
        if (code != 200 || turn != turns) return false
        if (said?.bool("on") != true) { forget(); return false }
        Prefs.whereSaid = state
        return true
    }

    /** Turn it on for this phone: null when it is on, else the server's words ("" for no answer). */
    suspend fun turnOn(ctx: Context): String? {
        val base = Personal.currentUrl()
        val client = Personal.clientFor(base)
        val (code, said) = client.where(on = true)
        if (code != 200) return said?.str("detail").orEmpty()
        turns++
        forget()
        Prefs.whereOn = true
        Prefs.whereOffWaiting = false
        say(ctx, client, base)
        return null
    }

    /** Off here at once; what the server holds is deleted now, or as soon as it is reached. */
    suspend fun turnOff() {
        turns++
        forget()
        Prefs.whereOffWaiting = true
        if (Personal.client().where(on = false).first == 200) Prefs.whereOffWaiting = false
    }

    /** Nothing about it is left on the phone. */
    fun forget() {
        Prefs.whereOn = false; Prefs.whereSaid = ""; Prefs.whereMisses = 0; Prefs.whereHome = ""
    }

    /** Unpaired: the server is asked to delete it with the key that is about to go. */
    fun unpaired() {
        if (Prefs.whereOn || Prefs.whereOffWaiting) {
            val token = Prefs.panelToken
            val client = AgentClient({ token }, Personal.currentUrl())
            CoroutineScope(Dispatchers.IO).launch { client.where(on = false) }
        }
        turns++
        forget()
        Prefs.whereOffWaiting = false
    }

    /** What the settings show: whether Home Assistant says it already. True when that changed. */
    suspend fun ask(): Boolean {
        val turn = turns
        val (code, said) = Personal.client().whereStatus()
        if (code != 200 || turn != turns) return false
        val was = byHomeAssistant to Prefs.whereOn
        byHomeAssistant = said?.str("by") == "home_assistant"
        if (Prefs.whereOn && said?.bool("on") == false) forget()
        return was != (byHomeAssistant to Prefs.whereOn)
    }
}

/** The settings' section: what it does in plain words, then the one button. */
internal fun PersonalSettingsActivity.whereSection(box: android.widget.LinearLayout) {
    box.addView(heading(getString(R.string.where_title)))
    if (!Prefs.whereOn) {
        if (PhoneWhere.byHomeAssistant) { box.addView(text(getString(R.string.where_ha), 15f)); return }
        box.addView(text(getString(if (Prefs.whereOffWaiting) R.string.where_off_waiting else R.string.where_short), 15f))
        box.addView(button(getString(R.string.where_turn_on)) {
            AlertDialog.Builder(this).setTitle(R.string.where_ask)
                .setMessage(listOf(R.string.where_how, R.string.where_who, R.string.where_limits).joinToString("\n\n") { getString(it) })
                .setPositiveButton(R.string.where_yes) { _, _ -> whereTurn(true) }
                .setNegativeButton(android.R.string.cancel, null).show()
        })
        return
    }
    box.addView(text(getString(when (Prefs.whereSaid) {
        WherePolicy.HOME -> R.string.where_on_home
        WherePolicy.AWAY -> R.string.where_on_away
        else -> R.string.where_on_unknown
    }), 15f, PersonalActivity.TEXT))
    box.addView(text(getString(R.string.where_limits), 15f))
    if (Prefs.publicUrl.isBlank()) box.addView(text(getString(R.string.where_no_public), 15f))
    box.addView(button(getString(R.string.where_turn_off)) { whereTurn(false) })
}
