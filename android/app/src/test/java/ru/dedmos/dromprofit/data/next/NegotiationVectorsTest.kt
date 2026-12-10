package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonNull
import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import ru.dedmos.dromprofit.data.next.api.ApiJson
import ru.dedmos.dromprofit.data.next.api.CarDetailDto
import ru.dedmos.dromprofit.data.next.api.toDomain
import ru.dedmos.dromprofit.presentation.screens.next.records.differenceLabel
import ru.dedmos.dromprofit.presentation.screens.next.records.negotiationPrices
import java.io.File

class NegotiationVectorsTest {
    @Test fun sharedEconomyVectorsKeepExactServerMoneyAndPresentation() {
        val file = File(requireNotNull(System.getProperty("dromProfitNegotiationVectors")))
        val vectors = file.reader(Charsets.UTF_8).use { JsonParser.parseReader(it).asJsonObject }
            .getAsJsonArray("economy")
        assertTrue(vectors.size() >= 16)
        for (entry in vectors) {
            val vector = entry.asJsonObject
            val name = vector["name"].asString
            val input = vector.getAsJsonObject("input")
            val expected = vector.getAsJsonObject("expected")
            val payload = apiCarJson().apply {
                getAsJsonObject("listing").add("price", input["listing_price"])
                getAsJsonObject("negotiation").apply {
                    add("negotiated_price", input["negotiated_price"])
                    add("seller_discount", expected["seller_discount"])
                }
                getAsJsonObject("economy").apply {
                    add("listing_price", input["listing_price"])
                    for (key in keySet().intersect(expected.keySet())) add(key, expected[key])
                }
            }
            val car = ApiJson.read(payload.toString(), CarDetailDto::class.java).toDomain()
            val prices = car.negotiationPrices()
            assertEquals(name, input["negotiated_price"].takeUnless { it == JsonNull.INSTANCE }?.asLong, prices.agreedPrice)
            assertEquals(name, expected["seller_discount"].takeUnless { it == JsonNull.INSTANCE }?.asLong, prices.sellerDiscount)
            assertEquals(name, expected["is_provisional"].asBoolean, prices.isProvisional)
            for (key in listOf("purchase_price", "expenses_total", "benefits_total", "acquisition_cost",
                "comparison_total", "target_purchase_price", "target_price_gap", "unpriced_expense_count",
                "red_tag_amount", "green_tag_amount")) {
                assertEquals("$name / $key", expected[key].asLong, car.economy.long(key))
            }
            when (expected["assessment"].asString) {
                "unavailable" -> {
                    assertNull(name, prices.difference)
                    assertNull(name, prices.differenceAt(prices.listingPrice))
                }
                else -> {
                    val gap = requireNotNull(prices.difference)
                    assertEquals(name, expected["target_price_gap"].asLong, gap)
                    val label = when (expected["assessment"].asString) {
                        "above" -> "Выше ориентира для торга"
                        "below" -> "Ниже ориентира для торга"
                        "equal" -> "Совпадает с ориентиром для торга"
                        else -> error("Unknown assessment in $name")
                    }
                    assertEquals(name, label, differenceLabel(gap))
                }
            }
        }
    }
}
