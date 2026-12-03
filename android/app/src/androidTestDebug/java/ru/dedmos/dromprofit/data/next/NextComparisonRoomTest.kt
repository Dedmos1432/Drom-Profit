package ru.dedmos.dromprofit.data.next

import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand

@RunWith(AndroidJUnit4::class)
class NextComparisonRoomTest {
    @Test
    fun persistsImportedAggregateAndIsolatesDemoScenarios() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = Room.inMemoryDatabaseBuilder(context, NextDatabase::class.java).build()
        try {
            val empty = DemoComparisonRepository(context.assets, database.snapshots(), "empty")
            val showcase = DemoComparisonRepository(context.assets, database.snapshots(), "showcase")
            assertEquals(6, showcase.getCars().size)
            assertTrue(empty.getCars().isEmpty())
            val attempt = WriteAttempt(WriteCommand("POST", "api/cars/import", mapOf("url" to "https://auto.drom.ru/demo/990000001.html")))
            val imported = requireNotNull(empty.execute(attempt))
            val repeated = requireNotNull(empty.execute(attempt))
            assertEquals(imported.id, repeated.id)
            assertEquals(1, empty.getCars().size)
            val restored = DemoComparisonRepository(context.assets, database.snapshots(), "empty")
            assertEquals(imported, restored.getCars().single())
            val duplicate = runCatching { restored.execute(attempt.copy(key = java.util.UUID.randomUUID().toString())) }.exceptionOrNull()
            assertEquals("duplicate_listing", (duplicate as ComparisonApiException).code)
            assertEquals(6, showcase.getCars().size)
        } finally {
            database.close()
        }
    }

    @Test
    fun linkedExpenseKeepsIdentityAndAmountUntilConfirmedReset() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = Room.inMemoryDatabaseBuilder(context, NextDatabase::class.java).build()
        try {
            val repository = DemoComparisonRepository(context.assets, database.snapshots(), "empty")
            var car = requireNotNull(repository.execute(WriteAttempt(WriteCommand("POST", "api/cars/import", mapOf("url" to "https://auto.drom.ru/demo/990000003.html")))))
            car = requireNotNull(repository.execute(attempt(car, "body/hood", mapOf("status" to "painted", "repair_required" to true, "paint_thickness_um" to 230.5, "comment" to "Сколы"))))
            val expenseId = requireNotNull(car.expenses.single().text("id"))
            car = requireNotNull(repository.execute(attempt(car, "expenses/$expenseId/amount", mapOf("amount" to 12_000L))))
            assertEquals(12_000L, car.economy.long("expenses_total"))
            car = requireNotNull(repository.execute(attempt(car, "body/hood", mapOf("status" to "painted", "repair_required" to true, "paint_thickness_um" to 240, "comment" to "Уточнение"))))
            assertEquals(expenseId, car.expenses.single().text("id"))
            assertEquals(12_000L, car.expenses.single().long("amount"))
            val reset = attempt(car, "body/hood", mapOf("status" to "unchecked", "repair_required" to false, "paint_thickness_um" to null, "comment" to null))
            val failure = runCatching { repository.execute(reset) }.exceptionOrNull() as ComparisonApiException
            val plan = requireNotNull(failure.confirmation)
            assertEquals("confirmation_required", failure.code)
            assertNotNull(plan.items.find { it.text("key") == expenseId })
            assertEquals(12_000L, repository.getCars().single().expenses.single().long("amount"))
            val confirmed = reset.copy(key = java.util.UUID.randomUUID().toString(), revision = plan.revision, confirmationToken = plan.token)
            val result = requireNotNull(repository.execute(confirmed))
            assertTrue(result.expenses.isEmpty())
            assertEquals(0L, result.economy.long("expenses_total"))
            assertEquals(result, repository.execute(confirmed))
            assertFalse(result.bodyParts.first { it.text("part_id") == "hood" }.flag("repair_required"))
        } finally {
            database.close()
        }
    }

    private fun attempt(car: CarDetail, suffix: String, body: Map<String, Any?>) = WriteAttempt(
        WriteCommand("PUT", "api/cars/${car.id}/$suffix", body, car.id), revision = car.revision,
    )
}
