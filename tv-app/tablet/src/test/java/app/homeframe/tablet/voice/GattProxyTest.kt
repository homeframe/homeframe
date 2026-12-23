package app.homeframe.tablet.voice

import app.homeframe.esphomeproto.MESSAGE_PARSERS
import app.homeframe.esphomeproto.MESSAGE_TYPES
import app.homeframe.esphomeproto.api.BluetoothConnectionsFreeResponse
import app.homeframe.esphomeproto.api.BluetoothDeviceConnectionResponse
import app.homeframe.esphomeproto.api.BluetoothDevicePairingResponse
import app.homeframe.esphomeproto.api.BluetoothDeviceRequestType
import app.homeframe.esphomeproto.api.BluetoothGATTErrorResponse
import app.homeframe.esphomeproto.api.BluetoothGATTGetServicesDoneResponse
import app.homeframe.esphomeproto.api.BluetoothGATTGetServicesResponse
import app.homeframe.esphomeproto.api.BluetoothGATTNotifyDataResponse
import app.homeframe.esphomeproto.api.BluetoothGATTNotifyResponse
import app.homeframe.esphomeproto.api.BluetoothGATTReadResponse
import app.homeframe.esphomeproto.api.BluetoothGATTWriteResponse
import app.homeframe.esphomeproto.api.BluetoothProxyFeature
import app.homeframe.esphomeproto.api.BluetoothDeviceRequest
import app.homeframe.esphomeproto.api.bluetoothDeviceRequest
import app.homeframe.esphomeproto.api.bluetoothGATTGetServicesRequest
import app.homeframe.esphomeproto.api.bluetoothGATTNotifyRequest
import app.homeframe.esphomeproto.api.bluetoothGATTReadDescriptorRequest
import app.homeframe.esphomeproto.api.bluetoothGATTReadRequest
import app.homeframe.esphomeproto.api.bluetoothGATTWriteDescriptorRequest
import app.homeframe.esphomeproto.api.bluetoothGATTWriteRequest
import app.homeframe.esphomeproto.api.deviceInfoResponse
import app.homeframe.esphomeproto.api.subscribeBluetoothConnectionsFreeRequest
import com.google.protobuf.ByteString
import com.google.protobuf.MessageLite
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.UUID

/** Battery Service (0x180F) with Battery Level (0x2A19: read, notify) and its CCCD (0x2902). */
private fun short(n: Int): UUID = UUID.fromString("%08x-0000-1000-8000-00805f9b34fb".format(n))
private val BATTERY = GattServiceInfo(short(0x180F), 0x0010, listOf(
    GattCharacteristicInfo(short(0x2A19), 0x0012, 0x12, listOf(GattDescriptorInfo(short(0x2902), 0x0013))),
))

/** A device that does what it is told at once, and records it. */
class FakeLink(val events: GattEvents, override val services: List<GattServiceInfo> = listOf(BATTERY)) : GattLink {
    override val mtu = 247
    val did = mutableListOf<String>()
    var closed = false
    var refuse = 0

    override fun read(handle: Int): Int = refuse.takeIf { it != 0 } ?: 0.also { did += "read $handle" }
    override fun readDescriptor(handle: Int): Int = 0.also { did += "readDescriptor $handle" }
    override fun write(handle: Int, data: ByteArray, withResponse: Boolean): Int =
        0.also { did += "write $handle ${data.hex()} $withResponse" }
    override fun writeDescriptor(handle: Int, data: ByteArray): Int = 0.also { did += "writeDescriptor $handle ${data.hex()}" }
    override fun notify(handle: Int, enable: Boolean): Int = 0.also { did += "notify $handle $enable" }
    override fun disconnect() { did += "disconnect" }
    override fun close() { closed = true }
}

class FakeConnector : GattConnector {
    val links = mutableListOf<Pair<String, FakeLink>>()
    var types = mutableListOf<Int>()
    override fun connect(address: String, addressType: Int, events: GattEvents): GattLink =
        FakeLink(events).also { links += address to it; types += addressType }
}

private fun ByteArray.hex() = joinToString("") { "%02x".format(it) }

/** What Home Assistant's aioesphomeapi sends, in its order (client.py `bluetooth_device_connect` and on). */
private const val ADDR = 0xA4C138123456L
private fun connect(addr: Long = ADDR, type: BluetoothDeviceRequestType = BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CONNECT_V3_WITHOUT_CACHE): BluetoothDeviceRequest =
    bluetoothDeviceRequest { address = addr; requestType = type; hasAddressType = true; addressType = 1 }

class GattCodecTest {
    @Test fun with_connections_the_flags_add_active_connections_and_remote_caching() {
        assertEquals(33 or 2 or 4, BluetoothProxyCodec.FEATURES_WITH_CONNECTIONS)
        // aioesphomeapi refuses to connect through a proxy without remote caching.
        assertTrue(BluetoothProxyCodec.FEATURES_WITH_CONNECTIONS and BluetoothProxyFeature.REMOTE_CACHING.flag != 0)
        assertEquals(0, BluetoothProxyCodec.FEATURES_WITH_CONNECTIONS and BluetoothProxyFeature.PAIRING.flag)
    }

    @Test fun a_uuid_is_its_high_then_low_64_bits_as_aioesphomeapi_joins_them() {
        assertEquals(listOf(0x0000180f00001000L, -0x7fffff7fa064cb05L), GattCodec.uuid(short(0x180F)))
        val (hi, lo) = GattCodec.uuid(short(0x2A19))
        assertEquals(short(0x2A19), UUID(hi, lo))
    }

    @Test fun an_address_back_to_a_mac() {
        assertEquals("A4:C1:38:12:34:56", GattProxy.mac(ADDR))
        assertEquals(ADDR, BluetoothProxyCodec.address(GattProxy.mac(ADDR)))
        assertEquals("00:00:00:00:00:01", GattProxy.mac(1))
    }

    @Test fun a_service_carries_its_characteristics_and_descriptors_by_handle() {
        val msg = BluetoothGATTGetServicesResponse.parseFrom(GattCodec.service(ADDR, BATTERY).toByteArray())
        assertEquals(ADDR, msg.address)
        val s = msg.getServices(0)
        assertEquals(0x10, s.handle)
        assertEquals(short(0x180F), UUID(s.getUuid(0), s.getUuid(1)))
        val c = s.getCharacteristics(0)
        assertEquals(0x12, c.handle)
        assertEquals(0x12, c.properties)
        assertEquals(0x13, c.getDescriptors(0).handle)
        assertEquals(short(0x2902), UUID(c.getDescriptors(0).getUuid(0), c.getDescriptors(0).getUuid(1)))
    }

    @Test fun the_messages_have_esphome_s_ids() {
        assertEquals(BluetoothDeviceRequest.parser(), MESSAGE_PARSERS[68])
        assertEquals(69, MESSAGE_TYPES[BluetoothDeviceConnectionResponse::class.java])
        assertEquals(71, MESSAGE_TYPES[BluetoothGATTGetServicesResponse::class.java])
        assertEquals(72, MESSAGE_TYPES[BluetoothGATTGetServicesDoneResponse::class.java])
        assertEquals(79, MESSAGE_TYPES[BluetoothGATTNotifyDataResponse::class.java])
        assertEquals(81, MESSAGE_TYPES[BluetoothConnectionsFreeResponse::class.java])
        assertEquals(82, MESSAGE_TYPES[BluetoothGATTErrorResponse::class.java])
    }
}

class GattProxyTest {
    private val sent = mutableListOf<MessageLite>()
    private val connector = FakeConnector()

    private fun TestScope.proxy(limit: Int = 3) = GattProxy(connector, backgroundScope, { sent += it }, limit)

    private inline fun <reified T> got(): List<T> = sent.filterIsInstance<T>()
    private fun free() = got<BluetoothConnectionsFreeResponse>().last()

    @Test fun a_whole_session_as_home_assistant_runs_it() = runTest {
        val p = proxy()
        p.handle(subscribeBluetoothConnectionsFreeRequest { })
        assertEquals(3, free().free)
        assertEquals(3, free().limit)

        p.handle(connect())
        assertEquals("A4:C1:38:12:34:56", connector.links[0].first)
        assertEquals(listOf(1), connector.types)
        assertEquals(2, free().free)
        assertEquals(listOf(ADDR), free().allocatedList)
        // Connecting: nothing works yet.
        p.handle(bluetoothGATTGetServicesRequest { address = ADDR })
        assertEquals(GattProxy.ERROR_NOT_CONNECTED, got<BluetoothGATTErrorResponse>().last().error)

        val link = connector.links[0].second
        link.events.connected(247)
        runCurrent()
        val up = got<BluetoothDeviceConnectionResponse>().last()
        assertTrue(up.connected)
        assertEquals(247, up.mtu)
        assertEquals(0, up.error)

        sent.clear()
        p.handle(bluetoothGATTGetServicesRequest { address = ADDR })
        assertEquals(1, got<BluetoothGATTGetServicesResponse>().size)
        assertTrue(sent.last() is BluetoothGATTGetServicesDoneResponse)

        // start_notify: register, answered at once; Home Assistant writes the CCCD itself.
        p.handle(bluetoothGATTNotifyRequest { address = ADDR; handle = 0x12; enable = true })
        assertEquals(0x12, got<BluetoothGATTNotifyResponse>().single().handle)
        p.handle(bluetoothGATTWriteDescriptorRequest { address = ADDR; handle = 0x13; data = ByteString.copyFrom(byteArrayOf(1, 0)) })
        link.events.wrote(0x13, 0)
        runCurrent()
        assertEquals(0x13, got<BluetoothGATTWriteResponse>().single().handle)

        p.handle(bluetoothGATTReadRequest { address = ADDR; handle = 0x12 })
        link.events.read(0x12, byteArrayOf(87), 0)
        runCurrent()
        assertArrayEquals(byteArrayOf(87), got<BluetoothGATTReadResponse>().single().data.toByteArray())

        p.handle(bluetoothGATTReadDescriptorRequest { address = ADDR; handle = 0x13 })
        p.handle(bluetoothGATTWriteRequest { address = ADDR; handle = 0x12; response = false; data = ByteString.copyFrom(byteArrayOf(5)) })
        link.events.notified(0x12, byteArrayOf(86))
        runCurrent()
        assertArrayEquals(byteArrayOf(86), got<BluetoothGATTNotifyDataResponse>().single().data.toByteArray())
        assertEquals(listOf("notify 18 true", "writeDescriptor 19 0100", "read 18", "readDescriptor 19", "write 18 05 false"), link.did)

        p.handle(bluetoothDeviceRequest { address = ADDR; requestType = BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_DISCONNECT })
        assertEquals("disconnect", link.did.last())
        link.events.disconnected(0)
        runCurrent()
        assertEquals(false, got<BluetoothDeviceConnectionResponse>().last().connected)
        assertEquals(3, free().free)
        assertTrue(link.closed)
        // Late events of a closed connection are dropped.
        val before = sent.size
        link.events.notified(0x12, byteArrayOf(1))
        runCurrent()
        assertEquals(before, sent.size)
    }

    @Test fun at_most_the_limit_and_a_fourth_is_answered_not_connected() = runTest {
        val p = proxy(limit = 3)
        for (i in 1..3) p.handle(connect(ADDR + i))
        assertEquals(0, free().free)
        p.handle(connect(ADDR + 4))
        assertEquals(3, connector.links.size)
        val no = got<BluetoothDeviceConnectionResponse>().last()
        assertEquals(ADDR + 4, no.address)
        assertEquals(false, no.connected)
        // One goes: a slot is free again.
        connector.links[0].second.events.disconnected(0x08)
        runCurrent()
        assertEquals(0x08, got<BluetoothDeviceConnectionResponse>().last().error)
        assertEquals(1, free().free)
        p.handle(connect(ADDR + 4))
        assertEquals(4, connector.links.size)
    }

    @Test fun asked_again_while_connected_says_so_again_and_opens_nothing() = runTest {
        val p = proxy()
        p.handle(connect(type = BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CONNECT_V3_WITH_CACHE))
        connector.links[0].second.events.connected(100)
        runCurrent()
        p.handle(connect())
        assertEquals(1, connector.links.size)
        assertEquals(2, got<BluetoothDeviceConnectionResponse>().count { it.connected })
    }

    @Test fun a_failed_operation_is_a_gatt_error_for_its_handle() = runTest {
        val p = proxy()
        p.handle(connect())
        val link = connector.links[0].second
        link.events.connected(23)
        runCurrent()
        link.refuse = 0x01
        p.handle(bluetoothGATTReadRequest { address = ADDR; handle = 0x99 })
        val e = got<BluetoothGATTErrorResponse>().last()
        assertEquals(0x99, e.handle)
        assertEquals(0x01, e.error)
        link.events.read(0x12, ByteArray(0), 0x05)
        runCurrent()
        assertEquals(0x05, got<BluetoothGATTErrorResponse>().last().error)
    }

    @Test fun pairing_is_not_offered() = runTest {
        val p = proxy()
        p.handle(bluetoothDeviceRequest { address = ADDR; requestType = BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_PAIR })
        assertEquals(false, got<BluetoothDevicePairingResponse>().single().paired)
    }

    @Test fun home_assistant_gone_closes_every_connection_quietly() = runTest {
        val p = proxy()
        p.handle(connect(ADDR))
        p.handle(connect(ADDR + 1))
        sent.clear()
        p.dropAll()
        assertTrue(connector.links.all { it.second.closed })
        assertTrue(sent.isEmpty())
        assertEquals(emptyList<Long>(), p.allocated)
    }
}

class EspHomeGattTest {
    @Test fun the_device_routes_connections_to_the_proxy_and_a_disconnect_drops_them() = runTest {
        val server = StubServer()
        val connector = FakeConnector()
        val d = EspHomeDevice(
            coroutineContext = coroutineContext,
            server = server,
            deviceInfo = deviceInfoResponse { name = "test"; bluetoothProxyFeatureFlags = BluetoothProxyCodec.FEATURES_WITH_CONNECTIONS },
            voiceAssistant = VoiceAssistant(coroutineContext, StubVoiceInput(), StubVoiceOutput()),
            bluetoothProxy = BluetoothProxy(FakeScanner()),
            gattConnector = connector,
        ).also { it.start() }
        server.connected.value = true
        runCurrent()
        d.handleMessage(subscribeBluetoothConnectionsFreeRequest { })
        d.handleMessage(connect())
        runCurrent()
        assertEquals(1, connector.links.size)
        assertEquals(2, server.sent.filterIsInstance<BluetoothConnectionsFreeResponse>().last().free)
        server.connected.value = false
        runCurrent()
        assertTrue(connector.links[0].second.closed)
        d.close()
    }

    @Test fun without_connections_the_requests_go_unanswered_as_before() = runTest {
        val server = StubServer()
        val d = EspHomeDevice(
            coroutineContext = coroutineContext,
            server = server,
            deviceInfo = deviceInfoResponse { name = "test" },
            voiceAssistant = VoiceAssistant(coroutineContext, StubVoiceInput(), StubVoiceOutput()),
            bluetoothProxy = BluetoothProxy(FakeScanner()),
        ).also { it.start() }
        d.handleMessage(connect())
        runCurrent()
        assertTrue(server.sent.none { it is BluetoothDeviceConnectionResponse || it is BluetoothConnectionsFreeResponse })
        d.close()
    }
}
