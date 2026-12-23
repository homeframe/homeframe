package app.homeframe.tablet.voice

import app.homeframe.esphomeproto.api.BluetoothDeviceRequest
import app.homeframe.esphomeproto.api.BluetoothDeviceRequestType
import app.homeframe.esphomeproto.api.BluetoothGATTGetServicesRequest
import app.homeframe.esphomeproto.api.BluetoothGATTNotifyRequest
import app.homeframe.esphomeproto.api.BluetoothGATTReadDescriptorRequest
import app.homeframe.esphomeproto.api.BluetoothGATTReadRequest
import app.homeframe.esphomeproto.api.BluetoothGATTWriteDescriptorRequest
import app.homeframe.esphomeproto.api.BluetoothGATTWriteRequest
import app.homeframe.esphomeproto.api.SubscribeBluetoothConnectionsFreeRequest
import app.homeframe.esphomeproto.api.bluetoothConnectionsFreeResponse
import app.homeframe.esphomeproto.api.bluetoothDeviceClearCacheResponse
import app.homeframe.esphomeproto.api.bluetoothDeviceConnectionResponse
import app.homeframe.esphomeproto.api.bluetoothDevicePairingResponse
import app.homeframe.esphomeproto.api.bluetoothDeviceUnpairingResponse
import app.homeframe.esphomeproto.api.bluetoothGATTCharacteristic
import app.homeframe.esphomeproto.api.bluetoothGATTDescriptor
import app.homeframe.esphomeproto.api.bluetoothGATTErrorResponse
import app.homeframe.esphomeproto.api.bluetoothGATTGetServicesDoneResponse
import app.homeframe.esphomeproto.api.bluetoothGATTGetServicesResponse
import app.homeframe.esphomeproto.api.bluetoothGATTNotifyDataResponse
import app.homeframe.esphomeproto.api.bluetoothGATTNotifyResponse
import app.homeframe.esphomeproto.api.bluetoothGATTReadResponse
import app.homeframe.esphomeproto.api.bluetoothGATTService
import app.homeframe.esphomeproto.api.bluetoothGATTWriteResponse
import com.google.protobuf.ByteString
import com.google.protobuf.MessageLite
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID

/** A GATT descriptor as the tablet found it: [handle] is what Home Assistant names it by. */
class GattDescriptorInfo(val uuid: UUID, val handle: Int)

/** A characteristic: [handle] is its value's handle, [properties] the GATT property bits. */
class GattCharacteristicInfo(val uuid: UUID, val handle: Int, val properties: Int, val descriptors: List<GattDescriptorInfo>)

/** A service: [handle] is its first handle. */
class GattServiceInfo(val uuid: UUID, val handle: Int, val characteristics: List<GattCharacteristicInfo>)

/**
 * What one connection tells the proxy, from any thread (Android's Bluetooth callbacks
 * come on binder threads): [GattProxy] queues each one and handles them in order.
 */
interface GattEvents {
    /** Connected and its services found ([GattLink.services]), at [mtu]. */
    fun connected(mtu: Int)

    /** Gone: a failed connect, the device's drop, or the end of a disconnect. [error] 0 for a clean one. */
    fun disconnected(error: Int)

    fun read(handle: Int, data: ByteArray, error: Int)

    fun wrote(handle: Int, error: Int)

    fun notified(handle: Int, data: ByteArray)
}

/**
 * One GATT connection (AndroidGatt.kt; a fake in tests). The operations return 0 when
 * started (the result comes to [GattEvents]) or an error at once, as ESPHome's do.
 * [notify] only registers on the tablet: Home Assistant writes the device's CCCD itself,
 * as it does with an ESP32 proxy.
 */
interface GattLink {
    val services: List<GattServiceInfo>
    val mtu: Int

    fun read(handle: Int): Int
    fun readDescriptor(handle: Int): Int
    fun write(handle: Int, data: ByteArray, withResponse: Boolean): Int
    fun writeDescriptor(handle: Int, data: ByteArray): Int
    fun notify(handle: Int, enable: Boolean): Int

    /** Disconnects; [GattEvents.disconnected] follows. */
    fun disconnect()

    /** Frees it at once, with nothing more reported. */
    fun close()
}

/** Opens connections (AndroidGatt.kt). [address] is `AA:BB:CC:DD:EE:FF`, [addressType] ESPHome's 0 public, 1 random. */
fun interface GattConnector {
    fun connect(address: String, addressType: Int, events: GattEvents): GattLink
}

/**
 * Active connections for the Bluetooth proxy (#241), as an ESP32 proxy offers them
 * (ESPHome's `bluetooth_proxy`, aioesphomeapi's client): Home Assistant asks the
 * tablet to connect to a device, reads its services, then reads, writes and
 * subscribes through it. At most [limit] at once (ESPHome's default, 3), each told
 * to Home Assistant as `BluetoothConnectionsFreeResponse`. Home Assistant caches a
 * device's services (remote caching): a connection asked "with cache" is still
 * discovered on the tablet, since Android needs its own objects for every operation,
 * and is reported connected once that is done. No pairing and no cache clearing (the
 * feature flags say so; asked anyway, both answer that they did not).
 *
 * [handle] is called from the ESPHome device's message loop; the connections' events
 * are queued and handled in order on [scope]. [send] is the device's sender.
 */
class GattProxy(
    private val connector: GattConnector,
    private val scope: CoroutineScope,
    private val send: suspend (MessageLite) -> Unit,
    val limit: Int = MAX_CONNECTIONS,
) {
    private class Conn(val address: Long, val link: GattLink, var connected: Boolean = false)

    private val lock = Mutex()
    private val conns = LinkedHashMap<Long, Conn>()
    private val events = Channel<suspend () -> Unit>(Channel.UNLIMITED)

    init {
        scope.launch { for (e in events) lock.withLock { e() } }
    }

    /** The addresses connected or connecting. */
    val allocated: List<Long> get() = conns.keys.toList()

    /** Whether the proxy takes [message]; [handle] answers it. */
    fun handles(message: MessageLite): Boolean = message is SubscribeBluetoothConnectionsFreeRequest ||
        message is BluetoothDeviceRequest || message is BluetoothGATTGetServicesRequest ||
        message is BluetoothGATTReadRequest || message is BluetoothGATTWriteRequest ||
        message is BluetoothGATTReadDescriptorRequest || message is BluetoothGATTWriteDescriptorRequest ||
        message is BluetoothGATTNotifyRequest

    suspend fun handle(message: MessageLite) = lock.withLock {
        when (message) {
            is SubscribeBluetoothConnectionsFreeRequest -> sendFree()
            is BluetoothDeviceRequest -> device(message)
            is BluetoothGATTGetServicesRequest -> services(message.address)
            is BluetoothGATTReadRequest -> op(message.address, message.handle) { it.read(message.handle) }
            is BluetoothGATTReadDescriptorRequest -> op(message.address, message.handle) { it.readDescriptor(message.handle) }
            is BluetoothGATTWriteRequest -> op(message.address, message.handle) {
                it.write(message.handle, message.data.toByteArray(), message.response)
            }
            is BluetoothGATTWriteDescriptorRequest -> op(message.address, message.handle) {
                it.writeDescriptor(message.handle, message.data.toByteArray())
            }
            is BluetoothGATTNotifyRequest -> {
                val c = conns[message.address]
                if (c == null || !c.connected) notConnected(message.address, message.handle)
                else {
                    val err = c.link.notify(message.handle, message.enable)
                    if (err != 0) gattError(message.address, message.handle, err)
                    else send(bluetoothGATTNotifyResponse { address = message.address; handle = message.handle })
                }
            }
            else -> Unit
        }
    }

    /** Home Assistant went away (or the proxy stops): every connection ends, with nothing sent. */
    suspend fun dropAll() = lock.withLock {
        for (c in conns.values) runCatching { c.link.close() }.onFailure { VLog.w("Bluetooth connection did not close cleanly", it) }
        if (conns.isNotEmpty()) VLog.i("Bluetooth proxy dropped ${conns.size} connection(s)")
        conns.clear()
    }

    @Suppress("DEPRECATION") // CONNECT (v1): answered as v3, never refused
    private suspend fun device(m: BluetoothDeviceRequest) {
        val addr = m.address
        when (m.requestType) {
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CONNECT,
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CONNECT_V3_WITH_CACHE,
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CONNECT_V3_WITHOUT_CACHE -> {
                val c = conns[addr]
                if (c != null) {
                    // Asked again: connected says so again; connecting answers when it is.
                    if (c.connected) sendConnection(addr, true, c.link.mtu, 0)
                    sendFree()
                    return
                }
                if (conns.size >= limit) {
                    VLog.w("Bluetooth proxy: no free connection")
                    sendConnection(addr, false, 0, 0)
                    sendFree()
                    return
                }
                val mac = mac(addr)
                VLog.i("Bluetooth proxy connecting to a device")
                val link = try {
                    connector.connect(mac, m.addressType.coerceIn(0, 1), Events(addr))
                } catch (e: Exception) {
                    VLog.w("Bluetooth connect refused", e)
                    sendConnection(addr, false, 0, ERROR_NOT_CONNECTED)
                    sendFree()
                    return
                }
                conns[addr] = Conn(addr, link)
                sendFree()
            }
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_DISCONNECT -> {
                val c = conns[addr]
                if (c == null) {
                    sendConnection(addr, false, 0, 0)
                    sendFree()
                } else c.link.disconnect()
            }
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_PAIR ->
                send(bluetoothDevicePairingResponse { address = addr; paired = false; error = ERROR_NOT_SUPPORTED })
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_UNPAIR ->
                send(bluetoothDeviceUnpairingResponse { address = addr; success = false; error = ERROR_NOT_SUPPORTED })
            BluetoothDeviceRequestType.BLUETOOTH_DEVICE_REQUEST_TYPE_CLEAR_CACHE ->
                send(bluetoothDeviceClearCacheResponse { address = addr; success = false; error = ERROR_NOT_SUPPORTED })
            else -> Unit
        }
    }

    /** The device's services, one message each (ESPHome's batching is for its small buffers), then done. */
    private suspend fun services(addr: Long) {
        val c = conns[addr]
        if (c == null || !c.connected) return notConnected(addr, 0)
        for (s in c.link.services) send(GattCodec.service(addr, s))
        send(bluetoothGATTGetServicesDoneResponse { address = addr })
    }

    private suspend fun op(addr: Long, handle: Int, run: (GattLink) -> Int) {
        val c = conns[addr]
        if (c == null || !c.connected) return notConnected(addr, handle)
        val err = run(c.link)
        if (err != 0) gattError(addr, handle, err)
    }

    private suspend fun notConnected(addr: Long, handle: Int) = gattError(addr, handle, ERROR_NOT_CONNECTED)

    private suspend fun gattError(addr: Long, h: Int, err: Int) =
        send(bluetoothGATTErrorResponse { address = addr; handle = h; error = err })

    private suspend fun sendConnection(addr: Long, isConnected: Boolean, mtuNow: Int, err: Int) =
        send(bluetoothDeviceConnectionResponse { address = addr; connected = isConnected; mtu = mtuNow; error = err })

    private suspend fun sendFree() = send(bluetoothConnectionsFreeResponse {
        free = (this@GattProxy.limit - conns.size).coerceAtLeast(0)
        limit = this@GattProxy.limit
        allocated += conns.keys
    })

    /** One connection's events, queued for the proxy's loop. A closed connection's late events are dropped. */
    private inner class Events(private val addr: Long) : GattEvents {
        private fun queue(e: suspend (Conn) -> Unit) {
            events.trySend { conns[addr]?.let { e(it) } }
        }

        override fun connected(mtu: Int) = queue { c ->
            c.connected = true
            VLog.i("Bluetooth proxy connected (mtu $mtu, ${c.link.services.size} services)")
            sendConnection(addr, true, mtu, 0)
            sendFree()
        }

        override fun disconnected(error: Int) = queue { c ->
            conns.remove(addr)
            runCatching { c.link.close() }
            VLog.i("Bluetooth proxy disconnected (${error})")
            sendConnection(addr, false, 0, error)
            sendFree()
        }

        override fun read(handle: Int, data: ByteArray, error: Int) = queue {
            if (error != 0) gattError(addr, handle, error)
            else send(bluetoothGATTReadResponse { address = addr; this.handle = handle; this.data = ByteString.copyFrom(data) })
        }

        override fun wrote(handle: Int, error: Int) = queue {
            if (error != 0) gattError(addr, handle, error)
            else send(bluetoothGATTWriteResponse { address = addr; this.handle = handle })
        }

        override fun notified(handle: Int, data: ByteArray) = queue {
            send(bluetoothGATTNotifyDataResponse { address = addr; this.handle = handle; this.data = ByteString.copyFrom(data) })
        }
    }

    companion object {
        /** ESPHome's default `active` connection slots (BLUETOOTH_PROXY_MAX_CONNECTIONS = 3). */
        const val MAX_CONNECTIONS = 3

        /** ESPHome's GATT_ERR_NOT_CONNECTED. */
        const val ERROR_NOT_CONNECTED = -1

        /** ESP-IDF's ESP_GATT_REQ_NOT_SUPPORTED (0x06): pairing and cache clearing. */
        const val ERROR_NOT_SUPPORTED = 0x06

        /** `AA:BB:CC:DD:EE:FF` from the uint64 ESPHome sends (BluetoothProxyCodec.address's inverse). */
        fun mac(address: Long): String = (5 downTo 0).joinToString(":") { "%02X".format((address shr (it * 8)) and 0xFF) }
    }
}

/** The services' wire form, apart so tests check it field by field. */
object GattCodec {
    /** A UUID as ESPHome's 128-bit pair: the high 64 bits, then the low (aioesphomeapi joins them so). */
    fun uuid(u: UUID): List<Long> = listOf(u.mostSignificantBits, u.leastSignificantBits)

    fun service(addr: Long, s: GattServiceInfo) = bluetoothGATTGetServicesResponse {
        address = addr
        services += bluetoothGATTService {
            uuid += GattCodec.uuid(s.uuid)
            handle = s.handle
            for (c in s.characteristics) characteristics += bluetoothGATTCharacteristic {
                uuid += GattCodec.uuid(c.uuid)
                handle = c.handle
                properties = c.properties
                for (d in c.descriptors) descriptors += bluetoothGATTDescriptor {
                    uuid += GattCodec.uuid(d.uuid)
                    handle = d.handle
                }
            }
        }
    }
}
