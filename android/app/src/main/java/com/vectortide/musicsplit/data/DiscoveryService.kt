package com.vectortide.musicsplit.data

import android.content.Context
import android.net.wifi.WifiManager
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import java.net.URL

/**
 * 局域网服务发现。
 *
 * 策略（按可靠性从高到低）：
 * 1. 读取 DHCP 网关，优先探测网关上的 8711/8710（PC 当热点或同网段时最常命中）；
 * 2. 并行探测本机 /24 网段的候选端口；
 * 3. 监听网关与引擎的 UDP 广播（默认 47777）。
 */
class DiscoveryService(private val context: Context) {

    companion object {
        private const val TAG = "DiscoveryService"
        const val DISCOVERY_PORT = 47777
        val CANDIDATE_PORTS = listOf(8711, 8710)
        private const val PROBE_THREADS = 96
        private const val CONNECT_TIMEOUT_MS = 150
        private const val READ_TIMEOUT_MS = 350
    }

    data class Discovered(
        val name: String,
        val kind: String,
        val host: String,
        val port: Int,
        val version: String,
    ) {
        val url: String get() = "http://$host:$port"
    }

    suspend fun discover(timeoutMs: Int = 4000): List<Discovered> = withContext(Dispatchers.IO) {
        val results = LinkedHashMap<String, Discovered>()
        val wifiLock = acquireWifiLock()
        try {
            val deadline = System.currentTimeMillis() + timeoutMs

            // 网关优先：命中率最高，且结果排在最前
            val gateway = dhcpGateway()
            if (gateway != null) {
                for (port in CANDIDATE_PORTS) {
                    probeHttp(gateway, port)?.let { results[it.url] = it }
                }
            }

            // 同一网段并行扫描
            val hosts = subnetHosts()
            probeHosts(hosts, deadline, results)

            // 广播兜底
            val remaining = (deadline - System.currentTimeMillis()).coerceIn(300L, 1800L)
            listenBroadcast(remaining.toInt(), results)
        } finally {
            runCatching { wifiLock?.release() }.onFailure { Log.w(TAG, "释放 WifiLock 失败", it) }
        }
        results.values.toList()
    }

    // ---------------- 探测 ----------------

    private fun dhcpGateway(): String? {
        return try {
            val manager = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
            val info = manager?.dhcpInfo ?: return null
            val raw = info.gateway
            if (raw == 0) return null
            val bytes = byteArrayOf(
                (raw and 0xFF).toByte(),
                ((raw shr 8) and 0xFF).toByte(),
                ((raw shr 16) and 0xFF).toByte(),
                ((raw shr 24) and 0xFF).toByte(),
            )
            InetAddress.getByAddress(bytes).hostAddress
        } catch (error: Exception) {
            Log.w(TAG, "读取网关失败", error)
            null
        }
    }

    private fun subnetHosts(): List<String> {
        val own = localIpv4Addresses().map { it.first }.distinct()
        if (own.isEmpty()) return emptyList()
        val hosts = mutableListOf<String>()
        for (ip in own) {
            val prefix = ip.substringBeforeLast('.', missingDelimiterValue = "")
            if (prefix.isEmpty()) continue
            for (host in 1..254) {
                hosts += "$prefix.$host"
            }
        }
        return hosts
    }

    private fun probeHosts(hosts: List<String>, deadline: Long, results: MutableMap<String, Discovered>) {
        if (hosts.isEmpty()) return
        val cursor = java.util.concurrent.atomic.AtomicInteger(0)
        val workers = (1..PROBE_THREADS).map {
            Thread {
                while (System.currentTimeMillis() < deadline) {
                    val index = cursor.getAndIncrement()
                    if (index >= hosts.size) return@Thread
                    val host = hosts[index]
                    for (port in CANDIDATE_PORTS) {
                        if (System.currentTimeMillis() > deadline) return@Thread
                        val found = probeHttp(host, port) ?: continue
                        synchronized(results) { results[found.url] = found }
                        return@Thread
                    }
                }
            }.apply { isDaemon = true }
        }
        workers.forEach { it.start() }
        for (worker in workers) {
            val left = deadline - System.currentTimeMillis()
            if (left <= 0) break
            worker.join(left + 200)
        }
    }

    private fun probeHttp(host: String, port: Int): Discovered? {
        var connection: HttpURLConnection? = null
        return try {
            connection = URL("http://$host:$port/api/health").openConnection() as HttpURLConnection
            connection.connectTimeout = CONNECT_TIMEOUT_MS
            connection.readTimeout = READ_TIMEOUT_MS
            connection.requestMethod = "GET"
            connection.useCaches = false
            if (connection.responseCode != 200) {
                return null
            }
            val text = connection.inputStream.bufferedReader().use { it.readText() }
            val json = JSONObject(text)
            Discovered(
                name = json.optString("service", "MusicSplit"),
                kind = json.optString("kind", "engine"),
                host = host,
                port = port,
                version = json.optString("version"),
            )
        } catch (error: Exception) {
            null
        } finally {
            connection?.disconnect()
        }
    }

    private fun listenBroadcast(timeoutMs: Int, results: MutableMap<String, Discovered>) {
        var socket: DatagramSocket? = null
        try {
            socket = DatagramSocket(null).apply {
                reuseAddress = true
                broadcast = true
                soTimeout = 400
                bind(InetSocketAddress(DISCOVERY_PORT))
            }
            val buffer = ByteArray(2048)
            val deadline = System.currentTimeMillis() + timeoutMs
            while (System.currentTimeMillis() < deadline) {
                val packet = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(packet)
                } catch (timeout: SocketTimeoutException) {
                    continue
                }
                val text = String(packet.data, 0, packet.length, Charsets.UTF_8)
                val json = runCatching { JSONObject(text) }.getOrNull() ?: continue
                val port = json.optInt("port", 0)
                if (port <= 0) continue
                val host = packet.address?.hostAddress ?: continue
                val item = Discovered(
                    name = json.optString("service", "MusicSplit"),
                    kind = json.optString("kind", "engine"),
                    host = host,
                    port = port,
                    version = json.optString("version"),
                )
                synchronized(results) { results[item.url] = item }
            }
        } catch (error: Exception) {
            Log.w(TAG, "广播监听失败", error)
        } finally {
            socket?.close()
        }
    }

    /** 返回 (IPv4 地址, 网卡名)。 */
    fun localIpv4Addresses(): List<Pair<String, String>> {
        val list = mutableListOf<Pair<String, String>>()
        try {
            for (networkInterface in NetworkInterface.getNetworkInterfaces()) {
                if (!networkInterface.isUp || networkInterface.isLoopback) continue
                for (address in networkInterface.inetAddresses) {
                    if (address is Inet4Address && !address.isLoopbackAddress) {
                        address.hostAddress?.let { list += it to networkInterface.name }
                    }
                }
            }
        } catch (error: Exception) {
            Log.w(TAG, "读取网卡失败", error)
        }
        return list
    }

    private fun acquireWifiLock(): WifiManager.WifiLock? {
        return try {
            val manager = context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? WifiManager
            manager?.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "MusicSplit:discovery")?.apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (error: Exception) {
            Log.w(TAG, "获取 WifiLock 失败", error)
            null
        }
    }
}