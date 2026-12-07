package ru.dedmos.dromprofit.data

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import java.net.URI

internal val showcasePhotoNames = setOf(
    "camry-xv50-silver.jpg", "mazda6-gj.jpg", "kia-optima-jf-2018.jpg",
    "accord-ix.jpg", "rav4-xa40.jpg", "x-trail-t32.jpg",
)

internal fun networkPhotoUrl(reference: String, apiBaseUrl: String): HttpUrl? {
    val api = apiBaseUrl.toHttpUrlOrNull() ?: return null
    val image = reference.toHttpUrlOrNull() ?: return null
    if (image.username.isNotEmpty() || image.password.isNotEmpty() || image.fragment != null) return null
    if (image.host == "assets.example.test") {
        val original = runCatching { URI(reference) }.getOrNull() ?: return null
        val filename = image.encodedPath.removePrefix("/demo/vehicles/")
        if (!image.isHttps || image.port != 443 || image.query != null ||
            filename !in showcasePhotoNames || original.rawPath != "/demo/vehicles/$filename" ||
            api.host == "assets.example.test"
        ) return null
        return api.newBuilder().encodedPath("/demo/vehicles/$filename").query(null).fragment(null).build()
    }
    val sameOrigin = image.scheme == api.scheme && image.host == api.host && image.port == api.port
    val approvedPhoto = image.isHttps && image.port == 443 && image.query == null &&
        image.host in setOf("s12.auto.drom.ru", "s31.auto.drom.ru", "s.auto.drom.ru")
    return image.takeIf { sameOrigin || approvedPhoto }
}
