package app.homeframe.tablet

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** When a person's own PIN is kept behind their finger or face, and when it goes (#400, PinVault.kt). */
class PinVaultTest {
    /** The phone's keystore, with a key that needs no finger: what the vault decides is the same. */
    private class Store : PinStore {
        override var able = true
        override var declined = false
        var text: String? = null
        var key: SecretKey? = null
        var unsure = false
        override fun sealer(): Cipher? {
            key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
            return Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key) }
        }
        override fun opener(iv: ByteArray): PinKey {
            if (unsure) return PinKey.Unsure
            val k = key ?: return PinKey.Gone
            return PinKey.Ready(Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.DECRYPT_MODE, k, GCMParameterSpec(128, iv)) })
        }
        override fun read() = text
        override fun write(text: String): Boolean { this.text = text; return true }
        override fun clear() { text = null; key = null }
    }

    private val store = Store()
    private val vault = PinVault(store)

    private fun keep(pin: String = "4321", mark: String = "m1") = vault.keep(pin, mark, vault.sealing()!!)
    private fun open(): String? = vault.opening()?.let { vault.open(it, it.cipher) }

    @Test fun `a PIN is kept sealed and comes back as typed`() {
        assertFalse(vault.kept)
        assertTrue(keep())
        assertTrue(vault.kept)
        assertFalse("never as it is", store.text!!.contains("4321"))
        assertEquals("4321", open())
    }

    @Test fun `it is offered only for a PIN the server marked as theirs, once`() {
        assertTrue(vault.offers("4321", "m1"))
        assertFalse("the server did not say it is theirs", vault.offers("4321", ""))
        assertFalse(vault.offers("321", "m1"))
        assertFalse(vault.offers("43 21", "m1"))
        keep()
        assertFalse("kept already", vault.offers("4321", "m1"))
        assertTrue("a new PIN", vault.offers("8765", "m2"))
        vault.declined = true
        assertFalse("they said not now", vault.offers("8765", "m2"))
        vault.declined = false
        store.able = false
        assertFalse("no finger or face here", vault.offers("8765", "m2"))
    }

    @Test fun `it goes when the server's mark of it changes or goes`() {
        keep()
        vault.check("m1")
        assertTrue(vault.kept)
        vault.check("m2")
        assertNull(store.text)
        keep()
        vault.check(null)
        assertFalse(vault.kept)
    }

    @Test fun `a finger added since ends it, a keystore that is busy does not`() {
        keep()
        store.unsure = true
        assertNull(open())
        assertNotNull(store.text)
        store.unsure = false
        store.key = null
        assertFalse(vault.kept)
        assertNull("what cannot be opened is not left behind", store.text)
    }

    @Test fun `let go of while the prompt is up, nothing is kept or opened`() {
        val sealing = vault.sealing()!!
        vault.forget() // unpaired, or a room's screen now
        assertFalse(vault.keep("4321", "m1", sealing))
        assertNull(store.text)
        keep()
        val opening = vault.opening()!!
        vault.forget()
        assertNull(vault.open(opening, opening.cipher))
    }

    @Test fun `a mark changed on the disk opens nothing`() {
        keep()
        store.text = store.text!!.replace("m1", "m2")
        assertNull(open())
        store.text = "{not json"
        assertFalse(vault.kept)
        vault.check("m1")
        assertNull("what cannot be read is thrown away", store.text)
    }
}
