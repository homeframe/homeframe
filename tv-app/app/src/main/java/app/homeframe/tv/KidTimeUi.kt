package app.homeframe.tv

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.AnimationVector1D
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.BiasAlignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.onPlaced
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.zIndex
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import kotlinx.coroutines.delay

/*
 * TV time for kids (#344, KidTime.kt): the "kid_time" screen over Home. It asks "Who's watching?"
 * (a kid's face, or Grown-up with a PIN), says why an app didn't open (time's up, chores first, an
 * app that isn't theirs), and takes a grown-up's PIN for more time or to let them watch before
 * the chores. And on Home, a calm chip: "Robin · 35 min left", which opens the screen to switch.
 */

/** What a kid's face says beside their name. */
@Composable
fun kidStateWords(kid: KidDay, leftS: Long?): String = when (KidTimeLogic.state(kid, KidTime.serverNow(), leftS ?: kid.left_s.toLong())) {
    "free" -> stringResource(R.string.kid_time_no_limit)
    "chores" -> stringResource(R.string.kid_time_after_chores)
    "bedtime" -> stringResource(R.string.kid_time_bedtime)
    "done" -> stringResource(R.string.kid_time_done)
    else -> stringResource(R.string.kid_time_left, KidTimeLogic.minutes(leftS ?: kid.left_s.toLong()))
}

/** Home's line for who is watching; nothing on a TV that doesn't ask. */
@Composable
fun KidTimeChip(look: Look, onOpen: () -> Unit) {
    val info = KidTime.info.collectAsState().value ?: return
    rememberNow()                                  // ticks, so the minutes count down on screen
    val kid = KidTimeLogic.kid(info, info.viewer)
    val words = when {
        info.viewer == KidTimeLogic.ADULT -> stringResource(R.string.kid_time_watching_adult)
        kid == null -> stringResource(R.string.kid_time_who)
        else -> stringResource(R.string.kid_time_chip, kid.name, kidStateWords(kid, KidTime.leftS(info)))
    }
    HeroButton(words, look, Modifier.padding(top = 12.dp), onClick = onOpen)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun KidTimeScreen(look: Look, activity: HomeActivity) {
    val info by KidTime.info.collectAsState()
    val why by KidTime.reason.collectAsState()
    // An answer from before this screen opened is not this screen's: the last pick's own "yes"
    // closed the picker again as it opened (#364)
    val older = remember { KidTime.answer.value }
    val answer = KidTime.answer.collectAsState().value.takeIf { it !== older }
    // "" the main card; "adult", "gate" or a number of minutes: the PIN pad for it
    var pinFor by remember { mutableStateOf("") }
    var offline by remember { mutableStateOf(false) }
    var asked by remember { mutableIntStateOf(0) }
    val close = { KidTime.reason.value = null; activity.screen.value = "home" }
    androidx.activity.compose.BackHandler { if (pinFor.isNotEmpty()) pinFor = "" else close() }
    val i = info
    if (i == null) { LaunchedEffect(Unit) { close() }; return }
    val kid = KidTimeLogic.kid(i, i.viewer)
    // A pick or a PIN the server took: back to Home, where the app can be opened again.
    LaunchedEffect(answer) {
        val (op, code) = answer ?: return@LaunchedEffect
        if (code.isEmpty() && op in setOf("viewer", "more", "gate")) { pinFor = ""; close() }
    }
    val sent: (Boolean) -> Unit = { ok -> offline = !ok; if (ok) asked++ }
    // No answer: the connection is gone without a word, which takes a while to show
    LaunchedEffect(asked) { if (asked > 0) { delay(ANSWER_MS); if (KidTime.answer.value == null) offline = true } }
    LaunchedEffect(answer) { if (answer != null) offline = false }
    // Minutes added or the chores let go from a phone meanwhile: nothing to say here any more
    rememberNow()
    val over = kid != null && KidTimeLogic.passed(why, kid, KidTime.leftS(i) ?: 1L)
    LaunchedEffect(over) { if (over && pinFor.isEmpty()) close() }
    val first = remember { FocusRequester() }
    Box(Modifier.fillMaxSize().background(look.veil(.8f)).padding(SAFE_X, SAFE_Y), contentAlignment = Alignment.Center) {
        Column(Modifier.widthIn(max = 1200.dp).glass(look).padding(40.dp, 32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            val error = when {
                offline -> stringResource(R.string.kid_time_failed)
                answer?.second == "pin_wrong" -> stringResource(R.string.kid_time_pin_wrong)
                answer?.second == "rate_limited" -> stringResource(R.string.kid_time_pin_wait)
                !answer?.second.isNullOrEmpty() -> stringResource(R.string.kid_time_failed)
                else -> ""
            }
            if (pinFor.isNotEmpty()) {
                // a kid with their own PIN (#364): theirs, or a grown-up's
                val picking = pinFor.removePrefix(KID_PIN).takeIf { pinFor.startsWith(KID_PIN) }
                // a grown-up's minutes more of a kid's console time (#367)
                val gaming = pinFor.removePrefix(CONSOLE_PIN).takeIf { pinFor.startsWith(CONSOLE_PIN) }
                val title = picking?.let { id -> stringResource(R.string.kid_time_pin_kid, KidTimeLogic.kid(i, id)?.name ?: "") }
                    ?: gaming?.let { id -> stringResource(R.string.kid_time_pin_console, KidTimeLogic.MORE.first(), KidTimeLogic.kid(i, id)?.name ?: "") }
                    ?: stringResource(R.string.kid_time_pin)
                val shownError = if (picking != null && answer?.second == "pin_wrong") stringResource(R.string.kid_time_pin_wrong_kid) else error
                PinPad(look, shownError, first, title) { pin ->
                    val person = kid?.id ?: ""
                    sent(when {
                        picking != null -> KidTime.pick(picking, pin)
                        gaming != null -> KidTime.more(gaming, KidTimeLogic.MORE.first(), pin, "console")
                        pinFor == "adult" -> KidTime.pick(KidTimeLogic.ADULT, pin)
                        pinFor == "gate" -> KidTime.openGate(person, pin)
                        else -> KidTime.more(person, pinFor.toIntOrNull() ?: 15, pin)
                    })
                }
                return@Column
            }
            val shown = if (kid == null) null else why
            when (shown) {
                KidVerdict.TIME_UP -> {
                    val bed = KidTimeLogic.bedtime(kid!!, KidTime.serverNow())
                    T(stringResource(if (bed) R.string.kid_time_bedtime_title else R.string.kid_time_up_title, kid.name),
                        40, look.text, FontWeight.Medium, maxLines = 2)
                    Spacer(Modifier.height(10.dp))
                    T(stringResource(if (bed) R.string.kid_time_bedtime_body else R.string.kid_time_up_body), 24, look.sub, maxLines = 3)
                    Spacer(Modifier.height(26.dp))
                    T(stringResource(R.string.kid_time_more), 22, look.sub)
                    Spacer(Modifier.height(12.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                        KidTimeLogic.MORE.forEachIndexed { n, minutes ->
                            HeroButton(stringResource(R.string.kid_time_more_minutes, minutes), look,
                                if (n == 0) Modifier.focusRequester(first) else Modifier) { pinFor = minutes.toString() }
                        }
                    }
                }
                KidVerdict.CHORES_FIRST -> {
                    T(stringResource(R.string.kid_time_chores_title, kid!!.name), 40, look.text, FontWeight.Medium, maxLines = 2)
                    Spacer(Modifier.height(10.dp))
                    T(pluralStringResource(R.plurals.kid_time_chores_body, kid.chores_left, kid.chores_left), 24, look.sub, maxLines = 2)
                    Spacer(Modifier.height(26.dp))
                    HeroButton(stringResource(R.string.kid_time_let), look, Modifier.focusRequester(first)) { pinFor = "gate" }
                }
                KidVerdict.BLOCKED -> {
                    T(stringResource(R.string.kid_time_blocked_title, kid!!.name), 40, look.text, FontWeight.Medium, maxLines = 2)
                    Spacer(Modifier.height(10.dp))
                    T(stringResource(R.string.kid_time_blocked_body), 24, look.sub, maxLines = 2)
                    Spacer(Modifier.height(26.dp))
                    HeroButton(stringResource(R.string.kid_time_back), look, Modifier.focusRequester(first), primary = true) { close() }
                }
                else -> {
                    T(stringResource(R.string.kid_time_who), 40, look.text, FontWeight.Medium)
                    Spacer(Modifier.height(10.dp))
                    T(stringResource(R.string.kid_time_who_body), 24, look.sub)
                    Spacer(Modifier.height(26.dp))
                    // Who's watching fans out from the first face (#373): everyone arrives from
                    // behind it, so the choice reads as one family of buttons, not a row that blinked in.
                    val fan = rememberFan()
                    // (as many lines as the family takes: one line squeezed the last buttons, the
                    // grown-up's among them, to nothing)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterHorizontally),
                        verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        i.people.take(8).forEachIndexed { n, one ->
                            Row(Modifier.fanned(fan, n), verticalAlignment = Alignment.CenterVertically) {
                                KidFace(one, look)
                                Spacer(Modifier.width(10.dp))
                                HeroButton(stringResource(R.string.kid_time_chip, one.name, kidStateWords(one, KidTime.leftOf(one.id))), look,
                                    if (n == 0) Modifier.focusRequester(first) else Modifier, primary = one.id == i.viewer) {
                                    if (one.pin && one.id != i.viewer) pinFor = KID_PIN + one.id else sent(KidTime.pick(one.id))
                                }
                            }
                        }
                        HeroButton(stringResource(R.string.kid_time_grown_up), look,
                            if (i.people.isEmpty()) Modifier.focusRequester(first) else Modifier) {
                            if (i.pin) pinFor = "adult" else offline = false
                        }
                    }
                    if (!i.pin) { Spacer(Modifier.height(14.dp)); T(stringResource(R.string.kid_time_pin_none), 20, look.sub, maxLines = 2) }
                    // A grown-up adds console time here too (#367): a kid's "+15" a kid with console time.
                    val gamers = i.people.filter { it.console != null }.take(8)
                    if (i.pin && gamers.isNotEmpty()) {
                        Spacer(Modifier.height(22.dp))
                        T(stringResource(R.string.kid_time_console), 22, look.sub)
                        Spacer(Modifier.height(12.dp))
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterHorizontally),
                            verticalArrangement = Arrangement.spacedBy(14.dp)) {
                            gamers.forEach { one ->
                                HeroButton(stringResource(R.string.kid_time_console_more, one.name, KidTimeLogic.MORE.first()), look) {
                                    pinFor = CONSOLE_PIN + one.id
                                }
                            }
                        }
                    }
                }
            }
            if (shown != null && shown != KidVerdict.WHO) {
                Spacer(Modifier.height(16.dp))
                HeroButton(stringResource(R.string.kid_time_switch), look) { KidTime.reason.value = KidVerdict.WHO }
            }
            if (error.isNotEmpty()) { Spacer(Modifier.height(14.dp)); T(error, 20, look.accentText, maxLines = 2) }
        }
    }
    LaunchedEffect(why, pinFor) { delay(150); runCatching { first.requestFocus() } }
}

/** How far the who's-watching fan has opened (0 stacked behind the first face, 1 open), and where each face rests. */
internal class Fan(val open: Animatable<Float, AnimationVector1D>) {
    val rest = mutableStateMapOf<Int, Offset>()
}

@Composable
private fun rememberFan(): Fan {
    val reduced = ReduceMotion.on
    val fan = remember { Fan(Animatable(if (reduced) 1f else 0f)) }
    LaunchedEffect(Unit) {
        // Remove animations (ReduceMotion): the row is simply there, open.
        if (reduced) fan.open.snapTo(1f) else fan.open.animateTo(1f, tween(FAN_MS, easing = FastOutSlowInEasing))
    }
    return fan
}

/** The house's base duration (tokens/root.css `--hd-motion-base`), as every screen opens a fan. */
internal const val FAN_MS = 220

/** One face of the fan: drawn from behind the first face out to its own place. A layer
 *  transform only: the row's layout (and its focus order) is the open row's from the start. */
private fun Modifier.fanned(fan: Fan, index: Int): Modifier = this
    .zIndex(-index.toFloat())
    .onPlaced { fan.rest[index] = it.positionInParent() }
    .graphicsLayer {
        val open = fan.open.value
        val first = fan.rest[0] ?: Offset.Zero
        val mine = fan.rest[index] ?: first
        translationX = (first.x - mine.x) * (1f - open)
        translationY = (first.y - mine.y) * (1f - open)
        alpha = if (index == 0) 1f else open
    }

/** How long an answer may take (a PIN check takes the server a second or two) before the screen says so. */
private const val ANSWER_MS = 10_000L
/** The PIN pad's `pinFor` for picking a kid who has a PIN: this, then their id. */
private const val KID_PIN = "kid:"
/** The PIN pad's `pinFor` for a grown-up's console minutes (#367): this, then the kid's id. */
private const val CONSOLE_PIN = "console:"

/** A kid's face on the picker (#364): their People photo in a ring of their color; the color
 *  alone while there is none, or it doesn't load. */
@Composable
private fun KidFace(kid: KidDay, look: Look) {
    val ring = colourOf(kid.colour) ?: look.accent
    val url = remember(kid.photo) { KidTimeLogic.photoUrl(Prefs.hubUrl, kid.photo) }
    var failed by remember(url) { mutableStateOf(false) }
    if (url == null || failed) {
        Box(Modifier.size(14.dp).clip(CircleShape).background(ring))
        return
    }
    val (x, y) = KidTimeLogic.faceBias(kid.crop)
    val zoom = kid.crop.zoom.coerceIn(1f, 4f)
    Box(Modifier.size(56.dp).clip(CircleShape).background(ring).padding(3.dp).clip(CircleShape)) {
        AsyncImage(url, null, Modifier.fillMaxSize().graphicsLayer {
            scaleX = zoom; scaleY = zoom; transformOrigin = TransformOrigin((x + 1) / 2, (y + 1) / 2)
        }, alignment = BiasAlignment(x, y), contentScale = ContentScale.Crop, onError = { failed = true })
    }
}

private fun colourOf(hex: String) =
    hex.takeIf { it.startsWith("#") }?.let { runCatching { androidx.compose.ui.graphics.Color(android.graphics.Color.parseColor(it)) }.getOrNull() }

/** A grown-up's PIN: the digits as dots, a pad for the remote's arrows, and its number keys too. */
@Composable
fun PinPad(look: Look, error: String, first: FocusRequester, title: String, onDone: (String) -> Unit) {
    var pin by remember { mutableStateOf("") }
    // Typed on the remote's number keys (#364): OK is where the next press goes, so the remote's
    // own OK button sends the PIN rather than adding the "1" that had the focus.
    val ok = remember { FocusRequester() }
    val press: (String) -> Unit = { key ->
        if (key != "ok") {
            pin = KidTimeLogic.pinAfter(pin, key)
        } else if (KidTimeLogic.pinReady(pin)) {
            onDone(pin)
            pin = ""
        }
    }
    Column(Modifier.onPreviewKeyEvent { e ->
        if (e.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
        val digit = DIGIT_KEYS[e.key] ?: return@onPreviewKeyEvent false
        press(digit)
        if (digit != "ok") runCatching { ok.requestFocus() }
        true
    }, horizontalAlignment = Alignment.CenterHorizontally) {
        T(title, 34, look.text, FontWeight.Medium, maxLines = 2)
        Spacer(Modifier.height(12.dp))
        // dots, never the digits: somebody else in the room can see the screen
        T(if (pin.isEmpty()) " " else "●".repeat(pin.length), 34, look.text)
        Spacer(Modifier.height(18.dp))
        // A number pad reads 1 2 3 from the left in every language, Arabic too (as a phone's
        // dial pad does): only the words around it follow the layout (#364).
        CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Ltr) { Column(horizontalAlignment = Alignment.CenterHorizontally) {
        for (row in PAD) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                for (key in row) {
                    val label = when (key) {
                        "del" -> stringResource(R.string.kid_time_pin_delete)
                        "ok" -> stringResource(R.string.kid_time_pin_ok)
                        else -> key
                    }
                    val focus = when (key) { "1" -> Modifier.focusRequester(first); "ok" -> Modifier.focusRequester(ok); else -> Modifier }
                    HeroButton(label, look, focus.width(150.dp),
                        primary = key == "ok") { press(key) }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
        } }
        if (error.isNotEmpty()) T(error, 20, look.accentText, maxLines = 2)
    }
}

private val PAD = listOf(listOf("1", "2", "3"), listOf("4", "5", "6"), listOf("7", "8", "9"), listOf("del", "0", "ok"))
private val DIGIT_KEYS = mapOf(
    Key.Zero to "0", Key.One to "1", Key.Two to "2", Key.Three to "3", Key.Four to "4",
    Key.Five to "5", Key.Six to "6", Key.Seven to "7", Key.Eight to "8", Key.Nine to "9",
    Key.NumPad0 to "0", Key.NumPad1 to "1", Key.NumPad2 to "2", Key.NumPad3 to "3", Key.NumPad4 to "4",
    Key.NumPad5 to "5", Key.NumPad6 to "6", Key.NumPad7 to "7", Key.NumPad8 to "8", Key.NumPad9 to "9",
    Key.Backspace to "del", Key.NumPadEnter to "ok",
)
