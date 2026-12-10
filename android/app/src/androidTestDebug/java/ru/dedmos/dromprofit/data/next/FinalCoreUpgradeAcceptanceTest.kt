package ru.dedmos.dromprofit.data.next

import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand

class FinalCoreUpgradeAcceptanceTest {
    @Test
    fun upgradedAppUsesTheSavedSessionAndCoreRefinement() = runBlocking {
        assumeTrue(InstrumentationRegistry.getArguments().getString("finalCoreUpgrade") == "true")
        require(BuildConfig.DROM_PROFIT_API_BASE_URL == "http://10.0.2.2:18080/")
        val repository = createNextRepository(InstrumentationRegistry.getInstrumentation().targetContext)
        var car = repository.getCars().single()
        assertEquals("Camry", car.listing.text("model"))
        assertTrue(car.notes.any { it.text("text") == "AndroidCoreUpgradeQa" })
        val previousRevision = car.revision

        fun attempt(method: String, path: String, body: Map<String, Any?>) =
            WriteAttempt(WriteCommand(method, "api/cars/${car.id}/$path", body, car.id), revision = car.revision)
        suspend fun save(command: WriteAttempt) {
            car = requireNotNull(repository.execute(command))
        }
        suspend fun body(part: String, history: String, work: String, estimate: Long? = null) {
            val fields = mapOf("status" to history, "work_kind" to work, "paint_thickness_um" to null)
            save(attempt("PUT", "body/$part", if (estimate == null) fields else fields + ("estimated_work_amount" to estimate)))
        }
        body("hood", "painted", "repair", 12_000L)
        val expense = car.expenses.single { it.text("body_part_id") == "hood" }
        body("hood", "painted", "replace")
        val replaced = car.expenses.single { it.text("body_part_id") == "hood" }
        assertEquals(expense.text("id"), replaced.text("id"))
        assertEquals(12_000L, replaced.long("amount"))
        assertEquals(expense.flag("included"), replaced.flag("included"))
        body("roof", "painted", "repair")
        body("front-bumper", "replaced", "repair")
        body("rear-bumper", "replaced", "replace")
        assertEquals(4L, car.bodySummary.long("checked_count"))
        assertEquals(2L, car.bodySummary.long("replacement_required_count"))
        assertEquals(2L, car.bodySummary.long("repair_count"))

        val defect = mapOf("title" to "Синтетический недостаток", "severity" to "minor", "requires_remediation" to false)
        val expenseCount = car.expenses.size
        save(attempt("POST", "defects", defect))
        assertEquals("found", car.technicalStatus)
        assertEquals(expenseCount, car.expenses.size)
        val id = car.defects.single().text("id")
        val enabled = defect + ("requires_remediation" to true)
        save(attempt("PUT", "defects/$id", enabled + ("estimated_work_amount" to 0L)))
        assertEquals(0L, car.expenses.single { it.text("technical_defect_id") == id }.long("amount"))
        save(attempt("PUT", "defects/$id", enabled + ("estimated_work_amount" to null)))
        assertNull(car.expenses.single { it.text("technical_defect_id") == id }.long("amount"))
        save(attempt("PUT", "defects/$id", enabled + ("estimated_work_amount" to 0L)))

        val remove = attempt("PUT", "defects/$id", defect)
        val failure = runCatching { repository.execute(remove) }.exceptionOrNull() as ComparisonApiException
        assertEquals("confirmation_required", failure.code)
        val plan = requireNotNull(failure.confirmation)
        assertEquals(0L, plan.items.single().long("amount"))
        assertEquals(car.revision, repository.getCar(car.id).revision)
        val confirmed = WriteAttempt(remove.command, revision = remove.revision, confirmationToken = plan.token)
        save(confirmed)
        val revision = car.revision
        save(confirmed)
        assertEquals(revision, car.revision)
        assertEquals(expenseCount, car.expenses.size)
        assertFalse(car.defects.single().flag("requires_remediation"))
        assertTrue(revision > previousRevision)
        assertTrue(repository.getCars().single().notes.any { it.text("text") == "AndroidCoreUpgradeQa" })
    }
}
