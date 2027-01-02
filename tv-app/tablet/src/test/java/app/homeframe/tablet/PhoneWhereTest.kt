package app.homeframe.tablet

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.net.InetAddress

/** Home or away from the home network, with no location (#400, PhoneWhere.kt). */
class PhoneWhereTest {
    private val home = WherePolicy.Look(wifi = true, vpn = false, homeKnown = true, homeAnswered = true, elsewhere = false)
    private val out = home.copy(wifi = false, homeAnswered = false, elsewhere = true)

    @Test fun `home is the home address answering over Wi-Fi`() {
        assertEquals("home" to 0, WherePolicy.decide(home, 1))
        assertEquals("it answered over mobile data: something carries it there", null to 0, WherePolicy.decide(home.copy(wifi = false), 0))
        assertEquals("a VPN reaches home from anywhere", null to 0, WherePolicy.decide(home.copy(vpn = true), 0))
        assertEquals("only a public address is known", null to 0, WherePolicy.decide(home.copy(homeKnown = false), 0))
    }

    @Test fun `away is the house answering from outside, on other Wi-Fi only the second time`() {
        assertEquals("away" to 0, WherePolicy.decide(out, 0))
        val (first, misses) = WherePolicy.decide(out.copy(wifi = true), 0)
        assertNull("one slow answer at home is not leaving", first)
        assertEquals("away", WherePolicy.decide(out.copy(wifi = true), misses).first)
        assertEquals("the server is down: it says nothing", null to 1, WherePolicy.decide(out.copy(elsewhere = false), 1))
        assertEquals(null to 0, WherePolicy.decide(out.copy(vpn = true), 1))
    }

    @Test fun `a home network's addresses and names are told from public ones`() {
        fun at(ip: String) = WherePolicy.isHomeAddress(InetAddress.getByName(ip))
        for (ip in listOf("192.168.50.5", "10.1.2.3", "172.16.0.9", "fd00::1", "fe80::1")) assertTrue(ip, at(ip))
        for (ip in listOf("203.0.113.5", "100.100.1.1", "2001:db8::1")) assertFalse(ip, at(ip))
        for (name in listOf("server", "server.local", "house.home.arpa")) assertTrue(name, WherePolicy.isHomeName(name))
        for (name in listOf("home.example.com", "192.168.50.5", "fd00::1", "")) assertFalse(name, WherePolicy.isHomeName(name))
    }

    @Test fun `the server can tell it to stop, and an older one says nothing`() {
        fun on(text: String) = WherePolicy.stillOn(Json.parseToJsonElement(text).jsonObject)
        assertFalse(on("""{"where":{"on":false,"by":"home_assistant"}}"""))
        assertTrue(on("""{"where":{"on":true,"state":"home"}}"""))
        assertTrue(on("{}"))
    }

    @Test fun `the widget hears that somebody is not known`() {
        fun unsure(text: String) = Household.from(Json.parseToJsonElement(text).jsonObject)!!.unsure
        assertTrue(unsure("""{"home":[],"away":["Sam"],"unsure":true}"""))
        assertFalse(unsure("""{"home":[],"away":["Sam"]}"""))
    }

    @Test fun `the page is told one of two words or nothing`() {
        assertTrue(WherePolicy.script(true, "away")!!.contains("__homeframeWhere='away'"))
        assertNull(WherePolicy.script(false, "away"))
        assertNull(WherePolicy.script(true, ""))
        assertNull(WherePolicy.script(true, "x';alert(1);'"))
    }

    @Test fun `the app asks for no location on Android 12 and later, and never in the background`() {
        val manifest = listOf("src/main/AndroidManifest.xml", "tablet/src/main/AndroidManifest.xml").map(::File).first { it.exists() }.readText()
        assertFalse(manifest.contains("ACCESS_BACKGROUND_LOCATION"))
        for (line in manifest.lines().filter { "_LOCATION\"" in it }) assertTrue(line, "maxSdkVersion=\"30\"" in line)
    }
}
