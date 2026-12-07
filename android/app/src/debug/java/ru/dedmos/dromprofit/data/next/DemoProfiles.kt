package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import ru.dedmos.dromprofit.data.showcasePhotoNames

/** Resolve the shared R1 catalogue into bundled photos only in the autonomous debug repository. */
internal fun decorateDemo(car: JsonObject) {
    val listing = car.getAsJsonObject("listing")
    fun localPhoto(url: String): String {
        val prefix = "https://assets.example.test/demo/vehicles/"
        val filename = url.removePrefix(prefix)
        return if (url.startsWith(prefix) && filename in showcasePhotoNames) {
            "file:///android_asset/demo/vehicles/$filename"
        } else url
    }
    listing.text("image_url")?.let { listing.addProperty("image_url", localPhoto(it)) }
    val photos = listing.getAsJsonArray("image_urls").map { localPhoto(it.asString) }
    listing.add("image_urls", JsonParser.parseString(NextJson.encode(photos)))
}
