package ru.dedmos.dromprofit.data.next

import okhttp3.Call
import okhttp3.Dns
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import ru.dedmos.dromprofit.BuildConfig
import java.net.InetAddress
import java.net.UnknownHostException
import java.util.concurrent.TimeUnit

internal fun endpointClient(): OkHttpClient {
    val builder = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .retryOnConnectionFailure(false).callTimeout(35, TimeUnit.SECONDS)
    val testIp = BuildConfig.DROM_PROFIT_TEST_IP
    val host = BuildConfig.DROM_PROFIT_API_BASE_URL.toHttpUrlOrNull()?.host
    if (BuildConfig.DEBUG && host != null && testIp in setOf("10.0.2.2", "127.0.0.1")) {
        builder.dns(object : Dns {
            override fun lookup(hostname: String): List<InetAddress> {
                // The opt-in closed profile must never fetch synthetic Live photos from Drom.
                if (hostname != host) throw UnknownHostException("Host is outside the isolated test stand")
                val address = testIp.split('.').map { it.toInt().toByte() }.toByteArray()
                return listOf(InetAddress.getByAddress(hostname, address))
            }
        })
    }
    return builder.build()
}

internal fun comparisonCalls(client: OkHttpClient): Call.Factory {
    val readClient = client.newBuilder().retryOnConnectionFailure(true).build()
    return Call.Factory { request ->
        if (request.method == "GET") readClient.newCall(request) else client.newCall(request)
    }
}
