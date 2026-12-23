package app.homeframe.tv

import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** "Type an address": Connect answers D-pad OK, and right at the address's end reaches it (#299). */
class AddressKeysTest {
    @Test fun okOnConnectPressesItWhenLetGo() {
        for (code in listOf(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER)) {
            assertEquals(AddressKeys.Act.SWALLOW, AddressKeys.onButton(code, down = true))
            assertEquals(AddressKeys.Act.PRESS, AddressKeys.onButton(code, down = false))
        }
    }

    @Test fun otherKeysAreLeftAlone() {
        assertEquals(AddressKeys.Act.NONE, AddressKeys.onButton(KeyEvent.KEYCODE_DPAD_LEFT, down = true))
        assertEquals(AddressKeys.Act.NONE, AddressKeys.onButton(KeyEvent.KEYCODE_BACK, down = false))
    }

    @Test fun rightLeavesTheFieldOnlyAtTheEnd() {
        assertTrue(AddressKeys.leavesField(KeyEvent.KEYCODE_DPAD_RIGHT, down = true, cursor = 5, length = 5))
        assertTrue(AddressKeys.leavesField(KeyEvent.KEYCODE_DPAD_RIGHT, down = true, cursor = 0, length = 0))
        assertFalse(AddressKeys.leavesField(KeyEvent.KEYCODE_DPAD_RIGHT, down = true, cursor = 2, length = 5))
        assertFalse(AddressKeys.leavesField(KeyEvent.KEYCODE_DPAD_RIGHT, down = false, cursor = 5, length = 5))
        assertFalse(AddressKeys.leavesField(KeyEvent.KEYCODE_DPAD_LEFT, down = true, cursor = 5, length = 5))
    }
}
