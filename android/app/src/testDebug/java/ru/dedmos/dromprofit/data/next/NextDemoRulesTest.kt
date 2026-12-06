package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.WriteCommand
import java.io.File

class NextDemoRulesTest {
    @Test
    fun projectionPreservesSharedSixCarEconomicResults() {
        val fixtures = fixture("comparison-six.json").asJsonArray
        fixtures.forEach { entry ->
            val car = entry.asJsonObject
            val expected = car.getAsJsonObject("economy").deepCopy()
            projectDemo(car)
            val economy = car.getAsJsonObject("economy")
            for (field in listOf("listing_price", "expenses_total", "benefits_total", "acquisition_cost", "comparison_total", "unpriced_expense_count")) {
                assertEquals(field, expected.get(field), economy.get(field))
            }
            val asking = expected.money("listing_price")
            val purchase = expected.money("price_after_bargain")
            val target = asking - expected.money("expenses_total") + expected.money("benefits_total")
            assertEquals(purchase, economy.money("purchase_price"))
            assertEquals(target, economy.money("target_purchase_price"))
            assertEquals(purchase - target, economy.money("target_price_gap"))
            assertEquals(expected.money("benefits_total"), economy.money("green_tag_amount"))
            val price = car.getAsJsonObject("negotiation").get("negotiated_price")
            if (purchase == asking) assertTrue(price.isJsonNull) else assertEquals(purchase, price.asLong)
        }
    }

    @Test
    fun demoSavesNegotiationAtTheListingPriceAndClearsItSeparately() {
        val car = fixture("import-clean-partial.json").asJsonObject
        val asking = car.getAsJsonObject("listing").money("price")
        val path = "api/cars/${car.text("id")}/negotiation"
        changeDemo(car, WriteCommand("PUT", path, mapOf("negotiated_price" to asking)))
        projectDemo(car)
        val result = car.getAsJsonObject("negotiation")
        assertEquals(asking, result.money("negotiated_price"))
        assertEquals(0L, result.money("seller_discount"))
        assertTrue(car.flag("has_user_records"))

        changeDemo(car, WriteCommand("DELETE", path))
        projectDemo(car)
        assertTrue(car.getAsJsonObject("negotiation").get("negotiated_price").isJsonNull)
        assertEquals(asking, car.getAsJsonObject("economy").money("purchase_price"))
    }

    @Test
    fun linkedDefectKeepsItsAmountAndRequiresLossConfirmationWhenReset() {
        val car = fixture("import-clean-partial.json").asJsonObject
        val carId = requireNotNull(car.text("id"))
        changeDemo(car, WriteCommand("POST", "api/cars/$carId/defects", mapOf("title" to "Тормоза", "comment" to null, "severity" to "moderate")))
        projectDemo(car)
        val expense = car.objects("expenses").single()
        val expenseId = requireNotNull(expense.text("id"))
        assertEquals("technical_defect", expense.text("origin"))
        assertTrue(expense.get("amount").isJsonNull)
        changeDemo(car, WriteCommand("PUT", "api/cars/$carId/expenses/$expenseId/amount", mapOf("amount" to 20_000L)))
        projectDemo(car)
        assertEquals(expenseId, car.objects("expenses").single().text("id"))
        assertEquals(20_000L, car.getAsJsonObject("economy").money("expenses_total"))
        val before = car.deepCopy()
        changeDemo(car, WriteCommand("PUT", "api/cars/$carId/technical-status", mapOf("status" to "clear")))
        projectDemo(car)
        assertFalse(demoLosses(before, car, "technical-status").isEmpty())
        assertTrue(car.objects("expenses").isEmpty())
        assertEquals("technical_clear", car.objects("benefits").single().text("source_key"))
    }

    @Test
    fun zeroIsPricedAndExcludedLinkedExpenseStaysVisible() {
        val car = fixture("import-clean-partial.json").asJsonObject
        val carId = requireNotNull(car.text("id"))
        changeDemo(car, WriteCommand("PUT", "api/cars/$carId/body/hood", mapOf("status" to "painted", "repair_required" to true, "paint_thickness_um" to 215.5, "comment" to null)))
        projectDemo(car)
        val id = requireNotNull(car.objects("expenses").single().text("id"))
        changeDemo(car, WriteCommand("PUT", "api/cars/$carId/expenses/$id/amount", mapOf("amount" to 0L)))
        projectDemo(car)
        assertEquals(0L, car.getAsJsonObject("economy").money("unpriced_expense_count"))
        changeDemo(car, WriteCommand("PUT", "api/cars/$carId/expenses/$id/inclusion", mapOf("included" to false)))
        projectDemo(car)
        assertEquals(1, car.objects("expenses").size)
        assertFalse(car.objects("expenses").single().flag("included"))
    }

    private fun fixture(name: String) = File("src/debug/assets/next/$name").reader().use { JsonParser.parseReader(it) }
}
