package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonObject
import com.google.gson.JsonParser

internal const val ApiCarId = "00000000-0000-4000-8000-000000000001"

/** Synthetic response captured through Nginx/TLS from Backend R1 575d4f2. */
internal fun apiCarJson(agreedPrice: Long? = 2_270_000L): JsonObject {
    val car = requireNotNull(object {}.javaClass.getResourceAsStream("/r2/car-detail.json"))
        .bufferedReader().use { JsonParser.parseReader(it).asJsonObject }
    car.addProperty("id", ApiCarId)
    car.addProperty("revision", 8)
    car.add("negotiation", JsonObject().apply {
        add("negotiated_price", agreedPrice?.let { com.google.gson.JsonPrimitive(it) })
        add("seller_discount", agreedPrice?.let { com.google.gson.JsonPrimitive(2_300_000L - it) })
    })
    for (element in car.getAsJsonArray("body_parts")) {
        val part = element.asJsonObject
        part.addProperty("work_kind", "repair".takeIf { part.get("repair_required").asBoolean })
    }
    car.getAsJsonArray("defects").forEach { it.asJsonObject.addProperty("requires_remediation", true) }
    car.getAsJsonObject("body_summary").addProperty("replacement_required_count", 0)
    return car
}
