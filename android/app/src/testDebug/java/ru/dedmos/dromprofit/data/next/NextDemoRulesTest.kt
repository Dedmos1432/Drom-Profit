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
            assertEquals(car.getAsJsonObject("listing").text("listing_id"), expected, car.getAsJsonObject("economy"))
        }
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
