package ru.dedmos.dromprofit.presentation

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.presentation.screens.next.records.formSpec
import ru.dedmos.dromprofit.presentation.screens.next.records.nextCharacteristic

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
    fun bargainAllowsZeroAndRequiresPriceToStayPositive() {
        val form = requireNotNull(formSpec(car(), "bargain", "edit"))
        assertEquals(mapOf("amount" to 0L), form.command(mapOf("amount" to "")).body)
        assertEquals(mapOf("amount" to 999999L), form.command(mapOf("amount" to "999999")).body)
        assertThrows(IllegalArgumentException::class.java) { form.command(mapOf("amount" to "1000000")) }
        assertThrows(IllegalArgumentException::class.java) { form.command(mapOf("amount" to "-1")) }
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
        "economy" to mapOf("listing_price" to 1000000L, "bargain" to 0L),
        "legal" to mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null),
        "usage" to mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null),
    ) + changes)
}
