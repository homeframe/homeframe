package app.homeframe.tablet.voice

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.BluetoothStatusCodes
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build

/**
 * Active connections for the proxy (GattProxy.kt) on Android's GATT client. Android
 * takes one operation at a time per connection, so each connection queues them and
 * starts the next when the last one's callback comes. Handles are Android's own:
 * a service's first handle and a characteristic's value handle ([instanceId]); a
 * descriptor's is not public on Android, so it is its characteristic's value handle
 * plus its place after it, which is where GATT puts descriptors. On connect the
 * tablet asks for the largest MTU (517, as ESPHome does) and finds the services
 * before it says connected.
 */
class AndroidGatt(context: Context) : GattConnector {
    private val ctx = context.applicationContext

    @SuppressLint("MissingPermission") // permitted() is checked first
    override fun connect(address: String, addressType: Int, events: GattEvents): GattLink {
        if (!permitted(ctx)) throw SecurityException("no Bluetooth connect permission")
        val adapter = ctx.getSystemService(BluetoothManager::class.java)?.adapter ?: throw IllegalStateException("no Bluetooth")
        if (!adapter.isEnabled) throw IllegalStateException("Bluetooth is off")
        val device = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            adapter.getRemoteLeDevice(address, if (addressType == 1) BluetoothDevice.ADDRESS_TYPE_RANDOM else BluetoothDevice.ADDRESS_TYPE_PUBLIC)
        } else adapter.getRemoteDevice(address)
        val link = Link(events)
        link.gatt = device.connectGatt(ctx, false, link.callback, BluetoothDevice.TRANSPORT_LE)
            ?: throw IllegalStateException("connectGatt refused")
        return link
    }

    @SuppressLint("MissingPermission")
    @Suppress("DEPRECATION") // the pre-13 calls, kept for Android 9 to 12
    private class Link(private val events: GattEvents) : GattLink {
        @Volatile var gatt: BluetoothGatt? = null
        @Volatile override var services: List<GattServiceInfo> = emptyList(); private set
        @Volatile override var mtu: Int = DEFAULT_MTU; private set
        @Volatile private var closed = false
        private val chars = HashMap<Int, BluetoothGattCharacteristic>()
        private val descs = HashMap<Int, BluetoothGattDescriptor>()
        private val queue = ArrayDeque<() -> Unit>()
        private var busy = false
        private var up = false
        @Volatile private var discovering = false

        /** Runs [op] now or after the ones before it; [op] calls [done] itself when it fails to start. */
        private fun enqueue(op: () -> Unit) {
            synchronized(queue) {
                if (busy) { queue.addLast(op); return }
                busy = true
            }
            op()
        }

        private fun done() {
            val next = synchronized(queue) {
                val n = queue.removeFirstOrNull()
                busy = n != null
                n
            }
            next?.invoke()
        }

        override fun read(handle: Int): Int {
            val c = chars[handle] ?: return INVALID_HANDLE
            enqueue {
                if (gatt?.readCharacteristic(c) != true) { events.read(handle, ByteArray(0), FAILURE); done() }
            }
            return 0
        }

        override fun readDescriptor(handle: Int): Int {
            val d = descs[handle] ?: return INVALID_HANDLE
            enqueue {
                if (gatt?.readDescriptor(d) != true) { events.read(handle, ByteArray(0), FAILURE); done() }
            }
            return 0
        }

        override fun write(handle: Int, data: ByteArray, withResponse: Boolean): Int {
            val c = chars[handle] ?: return INVALID_HANDLE
            val type = if (withResponse) BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT else BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE
            enqueue {
                val g = gatt
                val ok = when {
                    g == null -> false
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU -> g.writeCharacteristic(c, data, type) == BluetoothStatusCodes.SUCCESS
                    else -> { c.writeType = type; c.value = data; g.writeCharacteristic(c) }
                }
                if (!ok) { events.wrote(handle, FAILURE); done() }
            }
            return 0
        }

        override fun writeDescriptor(handle: Int, data: ByteArray): Int {
            val d = descs[handle] ?: return INVALID_HANDLE
            enqueue {
                val g = gatt
                val ok = when {
                    g == null -> false
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU -> g.writeDescriptor(d, data) == BluetoothStatusCodes.SUCCESS
                    else -> { d.value = data; g.writeDescriptor(d) }
                }
                if (!ok) { events.wrote(handle, FAILURE); done() }
            }
            return 0
        }

        override fun notify(handle: Int, enable: Boolean): Int {
            val c = chars[handle] ?: return INVALID_HANDLE
            return if (gatt?.setCharacteristicNotification(c, enable) == true) 0 else FAILURE
        }

        override fun disconnect() {
            val g = gatt
            if (g == null || !up) {
                // Still connecting: Android has nothing to disconnect; end it here.
                close()
                events.disconnected(0)
            } else g.disconnect()
        }

        override fun close() {
            if (closed) return
            closed = true
            runCatching { gatt?.close() }
            gatt = null
        }

        private fun discover(g: BluetoothGatt) {
            discovering = true
            if (!g.discoverServices()) g.disconnect()
        }

        private fun found(g: BluetoothGatt) {
            chars.clear()
            descs.clear()
            services = g.services.map { s ->
                GattServiceInfo(s.uuid, s.instanceId, s.characteristics.map { c ->
                    chars[c.instanceId] = c
                    GattCharacteristicInfo(c.uuid, c.instanceId, c.properties, c.descriptors.mapIndexed { i, d ->
                        val h = c.instanceId + 1 + i
                        descs[h] = d
                        GattDescriptorInfo(d.uuid, h)
                    })
                })
            }
        }

        val callback = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
                if (closed) return
                if (newState == BluetoothProfile.STATE_CONNECTED && status == BluetoothGatt.GATT_SUCCESS) {
                    up = true
                    if (!g.requestMtu(MAX_MTU)) discover(g)
                } else if (newState == BluetoothProfile.STATE_DISCONNECTED || status != BluetoothGatt.GATT_SUCCESS) {
                    up = false
                    close()
                    events.disconnected(if (status == BluetoothGatt.GATT_SUCCESS) 0 else status)
                }
            }

            override fun onMtuChanged(g: BluetoothGatt, mtu: Int, status: Int) {
                if (status == BluetoothGatt.GATT_SUCCESS) this@Link.mtu = mtu
                // Once, after the first exchange; a device's own later one only moves the MTU.
                if (!discovering) discover(g)
            }

            override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
                if (closed) return
                if (status != BluetoothGatt.GATT_SUCCESS) { g.disconnect(); return }
                found(g)
                events.connected(mtu)
            }

            // Android 13 and later call both the new callbacks and the old ones: the
            // new ones are used there, the old ones before.
            override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray, status: Int) {
                events.read(c.instanceId, value, status); done()
            }

            override fun onCharacteristicRead(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) return
                events.read(c.instanceId, c.value ?: ByteArray(0), status); done()
            }

            override fun onCharacteristicWrite(g: BluetoothGatt, c: BluetoothGattCharacteristic, status: Int) {
                events.wrote(c.instanceId, status); done()
            }

            override fun onDescriptorRead(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int, value: ByteArray) {
                events.read(handleOf(d), value, status); done()
            }

            override fun onDescriptorRead(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) return
                events.read(handleOf(d), d.value ?: ByteArray(0), status); done()
            }

            override fun onDescriptorWrite(g: BluetoothGatt, d: BluetoothGattDescriptor, status: Int) {
                events.wrote(handleOf(d), status); done()
            }

            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic, value: ByteArray) {
                events.notified(c.instanceId, value)
            }

            override fun onCharacteristicChanged(g: BluetoothGatt, c: BluetoothGattCharacteristic) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) return
                events.notified(c.instanceId, c.value ?: ByteArray(0))
            }
        }

        private fun handleOf(d: BluetoothGattDescriptor): Int = descs.entries.firstOrNull { it.value === d }?.key ?: 0
    }

    companion object {
        const val DEFAULT_MTU = 23
        const val MAX_MTU = 517
        /** ATT's Invalid Handle. */
        const val INVALID_HANDLE = 0x01
        const val FAILURE = BluetoothGatt.GATT_FAILURE

        /** Android 12 and later: Nearby devices' connect half (BLUETOOTH_CONNECT). Before 12, install-time. */
        fun permitted(ctx: Context): Boolean = Build.VERSION.SDK_INT < Build.VERSION_CODES.S ||
            ctx.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED
    }
}
