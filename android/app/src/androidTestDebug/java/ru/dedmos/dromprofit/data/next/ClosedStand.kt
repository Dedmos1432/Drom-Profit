package ru.dedmos.dromprofit.data.next

import androidx.test.platform.app.InstrumentationRegistry
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import ru.dedmos.dromprofit.BuildConfig

internal fun requireClosedStand(): HttpUrl {
    val port = InstrumentationRegistry.getArguments().getString("standPort")?.toInt() ?: 20449
    check(port in setOf(20449, 30449))
    val origin = BuildConfig.DROM_PROFIT_API_BASE_URL.toHttpUrl()
    check(origin.toString() == "https://drom-profit.ru:$port/")
    val ip = InstrumentationRegistry.getArguments().getString("standIp") ?: "10.0.2.2"
    check(ip in setOf("10.0.2.2", "127.0.0.1"))
    check(BuildConfig.DROM_PROFIT_TEST_IP == ip)
    return origin
}
