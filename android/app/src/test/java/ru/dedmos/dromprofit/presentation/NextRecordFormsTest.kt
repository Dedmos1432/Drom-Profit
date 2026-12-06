package ru.dedmos.dromprofit.presentation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.presentation.screens.next.records.formSpec
import ru.dedmos.dromprofit.presentation.screens.next.records.negotiatedPriceCommand
import ru.dedmos.dromprofit.presentation.screens.next.records.negotiationPrices
import ru.dedmos.dromprofit.presentation.screens.next.records.nextCharacteristic
import ru.dedmos.dromprofit.presentation.screens.next.records.readNegotiatedPrice

class NextRecordFormsTest {
    @Test
    fun expenseDistinguishesUnknownFromZeroAndRejectsFractionalRubles() {
        val form = requireNotNull(formSpec(car(), "expenses", "new"))
        val unknown = form.command(mapOf("title" to "Проверка подвески", "amount" to ""))
        assertEquals("POST", unknown.method)
        assertEquals("api/cars/car-1/expenses", unknown.path)
        assertTrue(requireNotNull(unknown.body).containsKey("amount"))
        assertNull(unknown.body?.get("amount"))
        assertEquals(0L, form.command(mapOf("title" to "Проверка подвески", "amount" to "0")).body?.get("amount"))
        assertThrows(IllegalArgumentException::class.java) {
            form.command(mapOf("title" to "Проверка подвески", "amount" to "100,50"))
        }
    }

    @Test
    fun linkedExpenseOnlyUpdatesItsEstimate() {
        val car = car("expenses" to listOf(mapOf("id" to "expense-1", "origin" to "technical_defect", "title" to "Подвеска", "amount" to 2000L)))
        val command = requireNotNull(formSpec(car, "expenses", "expense-1")).command(mapOf("amount" to "1 500"))
        assertEquals("PUT", command.method)
        assertEquals("api/cars/car-1/expenses/expense-1/amount", command.path)
        assertEquals(mapOf("amount" to 1500L), command.body)
    }

    @Test
    fun bodyResetExplicitlyClearsPaintRepairAndComment() {
        val car = car("body_parts" to listOf(mapOf("part_id" to "hood", "status" to "painted", "repair_required" to true, "paint_thickness_um" to 250.0, "comment" to "Вмятина")))
        val command = requireNotNull(formSpec(car, "body", "hood")).command(mapOf("status" to "unchecked", "repair_required" to "true", "paint_thickness_um" to "250", "comment" to "Вмятина"))
        assertEquals("api/cars/car-1/body/hood", command.path)
        assertEquals(mapOf("status" to "unchecked", "repair_required" to false, "paint_thickness_um" to null, "comment" to null), command.body)
    }

    @Test
    fun paintThicknessAcceptsZeroAndThreeDecimals() {
        val car = car("body_parts" to listOf(mapOf("part_id" to "hood", "status" to "unchecked")))
        val form = requireNotNull(formSpec(car, "body", "hood"))
        assertEquals(0.0, form.command(mapOf("status" to "original", "paint_thickness_um" to "0")).body?.get("paint_thickness_um"))
        assertEquals(123.456, form.command(mapOf("status" to "painted", "paint_thickness_um" to "123,456")).body?.get("paint_thickness_um"))
        assertThrows(IllegalArgumentException::class.java) {
            form.command(mapOf("status" to "painted", "paint_thickness_um" to "123.4567"))
        }
    }

    @Test
    fun clearLegalCheckDropsHiddenCategoriesAndUncheckedDropsComment() {
        val form = requireNotNull(formSpec(car("legal" to mapOf("status" to "found", "categories" to listOf("pledge"), "comment" to "Проверить")), "legal", "status"))
        val cleared = form.command(mapOf("status" to "clear", "cat_pledge" to "true", "comment" to "Проверено"))
        assertEquals(emptyList<String>(), cleared.body?.get("categories"))
        assertEquals("Проверено", cleared.body?.get("comment"))
        val reset = form.command(mapOf("status" to "unchecked", "cat_pledge" to "true", "comment" to "Проверено"))
        assertNull(reset.body?.get("comment"))
        assertThrows(IllegalArgumentException::class.java) { form.command(mapOf("status" to "found")) }
    }

    @Test
    fun negotiatedPriceUsesTheApiPriceAndCanBeDeleted() {
        val car = car()
        val command = car.negotiatedPriceCommand(850_000L)
        assertEquals("PUT", command.method)
        assertEquals("api/cars/car-1/negotiation", command.path)
        assertEquals("car-1", command.carId)
        assertEquals(mapOf("negotiated_price" to 850_000L), command.body)
        val delete = car.negotiatedPriceCommand(null)
        assertEquals("DELETE", delete.method)
        assertEquals(command.path, delete.path)
        assertNull(delete.body)
        assertEquals(mapOf("negotiated_price" to 1_000_000L), car.negotiatedPriceCommand(1_000_000L).body)
        assertEquals(mapOf("negotiated_price" to 1L), car.negotiatedPriceCommand(1L).body)
        assertThrows(IllegalArgumentException::class.java) { car.negotiatedPriceCommand(1_000_001L) }
        assertThrows(IllegalArgumentException::class.java) { car.negotiatedPriceCommand(0L) }
        assertEquals(850_000L, readNegotiatedPrice("850\u202f000"))
        assertNull(readNegotiatedPrice("850 000,50"))
        assertNull(readNegotiatedPrice("-1"))
    }

    @Test
    fun targetAndDifferenceUseTheIncludedServerTotalsFromTheWebExample() {
        val prices = car(
            "negotiation" to mapOf("negotiated_price" to 850_000L, "seller_discount" to 50_000L),
            "economy" to mapOf(
                "listing_price" to 900_000L, "purchase_price" to 850_000L,
                "target_purchase_price" to 750_000L, "target_price_gap" to 100_000L,
                "unpriced_expense_count" to 3L, "is_provisional" to true,
            ),
        ).negotiationPrices()
        assertEquals(850_000L, prices.agreedPrice)
        assertEquals(750_000L, prices.targetPrice)
        assertEquals(100_000L, prices.difference)
        assertEquals(50_000L, prices.sellerDiscount)
        assertTrue(prices.isProvisional)
        assertEquals(3L, prices.unpricedExpenses)
        assertEquals(0L, prices.differenceAt(750_000L))
        assertEquals(-10_000L, prices.differenceAt(740_000L))
    }

    @Test
    fun absentNegotiationUsesServerGapAndNonPositiveTargetHasNoDifference() {
        val economy = mapOf(
            "listing_price" to 900_000L, "purchase_price" to 900_000L,
            "target_purchase_price" to 750_000L, "target_price_gap" to 150_000L,
        )
        val withoutBargain = car("economy" to economy).negotiationPrices()
        assertNull(withoutBargain.agreedPrice)
        assertEquals(150_000L, withoutBargain.difference)
        val nonPositive = car("economy" to (economy + ("target_purchase_price" to 0L))).negotiationPrices()
        assertEquals(0L, nonPositive.targetPrice)
        assertNull(nonPositive.difference)
        val missingTotals = car().negotiationPrices()
        assertNull(missingTotals.targetPrice)
        assertNull(missingTotals.difference)
    }

    @Test
    fun refinementsPreserveEnumAndRejectUnknownOwnerCount() {
        val sunroof = requireNotNull(formSpec(car(), "overrides", "sunroof")).command(mapOf("value" to "yes", "comment" to ""))
        assertEquals(mapOf("value" to "yes", "comment" to null), sunroof.body)
        assertEquals("api/cars/car-1/overrides/sunroof", sunroof.path)
        val owners = requireNotNull(formSpec(car(), "overrides", "owner_count"))
        assertThrows(IllegalArgumentException::class.java) { owners.command(mapOf("value" to "0")) }
        assertEquals(10000L, owners.command(mapOf("value" to "10000")).body?.get("value"))
        assertThrows(IllegalArgumentException::class.java) { owners.command(mapOf("value" to "10001")) }
        assertEquals("2015", nextCharacteristic("year", 2015L))
    }

    @Test
    fun noteKeepsOptionalTitleNullableAndRequiresText() {
        val form = requireNotNull(formSpec(car(), "notes", "new"))
        val command = form.command(mapOf("title" to "  ", "text" to "  Спросить о двух ключах  "))
        assertEquals(mapOf("title" to null, "text" to "Спросить о двух ключах"), command.body)
        assertThrows(IllegalArgumentException::class.java) { form.command(mapOf("text" to "   ")) }
    }

    @Test
    fun reportRejectsCredentialsAndUnsupportedSchemes() {
        val form = requireNotNull(formSpec(car(), "report", "edit"))
        assertEquals("api/cars/car-1/report", form.command(mapOf("url" to "https://example.org/report?id=1")).path)
        listOf("https://user:secret@example.org/report", "javascript:alert(1)", "file:///tmp/report", "https://example.org/report name").forEach { url ->
            assertThrows(IllegalArgumentException::class.java) { form.command(mapOf("url" to url)) }
        }
    }

    @Test
    fun emptyInspectionCannotSetFoundUntilRecordExists() {
        val form = requireNotNull(formSpec(car(), "technical", "status"))
        assertFalse(form.controls(form.defaults).single().options.containsKey("found"))
        val populated = car("defects" to listOf(mapOf("id" to "defect-1", "title" to "Стук")))
        val populatedForm = requireNotNull(formSpec(populated, "technical", "status"))
        assertTrue(populatedForm.controls(populatedForm.defaults).single().options.containsKey("found"))
        assertEquals("api/cars/car-1/technical-status", populatedForm.command(mapOf("status" to "found")).path)
    }

    private fun car(vararg changes: Pair<String, Any?>): CarDetail = CarDetail(mapOf<String, Any?>(
        "id" to "car-1", "revision" to 3L,
        "listing" to mapOf("brand" to "Toyota", "model" to "Camry", "characteristics" to mapOf("year" to 2015L)),
        "economy" to mapOf("listing_price" to 1_000_000L),
        "legal" to mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null),
        "usage" to mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null),
    ) + changes)
}
