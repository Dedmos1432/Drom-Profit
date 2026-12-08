package ru.dedmos.dromprofit.presentation.viewmodels

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.domain.usecases.comparison.NextComparisonUseCases

@OptIn(ExperimentalCoroutinesApi::class)
class NextComparisonViewModelTest {
    @Before
    fun setMainDispatcher() {
        Dispatchers.setMain(StandardTestDispatcher())
    }

    @After
    fun resetMainDispatcher() {
        Dispatchers.resetMain()
    }

    @Test
    fun uncertainWriteRetryKeepsAttemptAndBlocksConcurrentSubmission() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        val command = noteCommand()
        repository.onWrite = {
            if (repository.attempts.size == 1) throw networkFailure()
            car(revision = 2)
        }
        var saved = 0

        model.write(command) { saved++ }
        model.write(command) { saved++ }
        advanceUntilIdle()
        assertEquals(1, repository.attempts.size)
        assertEquals(0, saved)
        assertNotNull(model.state.value.writeError)
        assertFalse(model.state.value.pending)

        model.write(command) { saved++ }
        advanceUntilIdle()
        assertEquals(repository.attempts[0], repository.attempts[1])
        assertEquals(1L, repository.attempts[1].revision)
        assertEquals(1, saved)
        assertEquals(2L, model.state.value.cars.single().revision)
        assertNull(model.state.value.writeError)
    }

    @Test
    fun confirmationUsesNewKeyAndServerRevisionThenReusesConfirmedAttempt() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        val plan = ConfirmationPlan(
            revision = 7,
            items = listOf(RecordData(mapOf("kind" to "expense", "title" to "Ремонт", "amount" to 1000L))),
            beforeTotal = 100_000,
            afterTotal = 99_000,
            token = "confirmation-token",
            expiresAt = "2099-01-01T00:00:00Z",
        )
        repository.onWrite = {
            when (repository.attempts.size) {
                1 -> throw ComparisonApiException("confirmation_required", "Подтвердите", status = 409, confirmation = plan)
                2 -> throw networkFailure()
                else -> car(revision = 8)
            }
        }
        var saved = 0

        model.write(noteCommand()) { saved++ }
        advanceUntilIdle()
        assertEquals(plan, model.state.value.confirmation)
        assertEquals(0, saved)

        model.confirm()
        advanceUntilIdle()
        val original = repository.attempts[0]
        val confirmed = repository.attempts[1]
        assertNotEquals(original.key, confirmed.key)
        assertEquals(original.command, confirmed.command)
        assertEquals(7L, confirmed.revision)
        assertEquals(plan.token, confirmed.confirmationToken)
        assertEquals(plan, model.state.value.confirmation)

        model.confirm()
        advanceUntilIdle()
        assertEquals(confirmed, repository.attempts[2])
        assertEquals(1, saved)
        assertNull(model.state.value.confirmation)
        assertNull(model.state.value.writeError)
    }

    @Test
    fun revisionConflictRefreshesCarAndPreservesOpenDialogAndInput() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        model.open(model.state.value.cars.single(), "notes/new")
        model.setUrl("https://auto.drom.ru/demo/102.html")
        repository.onWrite = {
            repository.cars = listOf(car(revision = 5))
            throw ComparisonApiException("revision_conflict", "Конфликт ревизии", status = 409)
        }

        model.write(noteCommand()) { error("A conflicting write must not complete") }
        advanceUntilIdle()
        assertEquals(5L, model.state.value.cars.single().revision)
        assertEquals(NextDialog("car-1", "notes/new"), model.state.value.dialog)
        assertEquals("https://auto.drom.ru/demo/102.html", model.state.value.url)
        assertNotNull(model.state.value.writeError)
        assertFalse(model.state.value.pending)
    }

    @Test
    fun staleConfirmationCannotBeRetriedAndExplicitSaveRequestsCurrentPlan() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        val command = WriteCommand("PUT", "api/cars/car-1/legal",
            mapOf("status" to "unchecked", "categories" to emptyList<String>()), "car-1")
        val oldPlan = ConfirmationPlan(1L, emptyList(), 100L, 100L, "old", "2099-01-01T00:00:00Z")
        val currentPlan = oldPlan.copy(revision = 2L, token = "current")
        model.open(model.state.value.cars.single(), "legal")
        repository.onWrite = {
            when (repository.attempts.size) {
                1 -> throw ComparisonApiException("confirmation_required", "План", 409, oldPlan)
                2 -> {
                    repository.cars = listOf(car(2L))
                    throw ComparisonApiException("revision_conflict", "Конфликт", 409)
                }
                3 -> throw ComparisonApiException("confirmation_required", "План", 409, currentPlan)
                4 -> car(3L)
                else -> error("Unexpected write")
            }
        }
        model.write(command) { error("Premature write") }
        advanceUntilIdle()
        model.confirm()
        advanceUntilIdle()
        assertNull(model.state.value.confirmation)
        assertEquals(2L, model.state.value.cars.single().revision)
        assertEquals(NextDialog("car-1", "legal"), model.state.value.dialog)
        model.confirm()
        advanceUntilIdle()
        assertEquals(2, repository.attempts.size)
        var saved = false
        model.write(command) { saved = true }
        advanceUntilIdle()
        assertEquals(currentPlan, model.state.value.confirmation)
        assertFalse(saved)
        model.confirm()
        advanceUntilIdle()
        assertTrue(saved)
        assertEquals(listOf(1L, 1L, 2L, 2L), repository.attempts.map { it.revision })
        assertEquals(listOf(null, "old", null, "current"), repository.attempts.map { it.confirmationToken })
        assertEquals(4, repository.attempts.map { it.key }.toSet().size)
        assertTrue(repository.attempts.all { it.command == command })
    }

    @Test
    fun delayedListCannotRestoreDeletedCar() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        val delayedList = CompletableDeferred<List<CarDetail>>()
        repository.onRead = { delayedList.await() }
        model.refresh()
        runCurrent()
        assertTrue(model.state.value.loading)

        repository.onWrite = { null }
        model.write(WriteCommand("DELETE", "api/cars/car-1", carId = "car-1")) {}
        runCurrent()
        assertTrue(model.state.value.cars.isEmpty())

        delayedList.complete(listOf(car(revision = 1)))
        advanceUntilIdle()
        assertTrue(model.state.value.cars.isEmpty())
        assertFalse(model.state.value.loading)
    }

    @Test
    fun delayedListCannotReplaceNewerRevision() = runTest {
        val repository = FakeRepository()
        val model = NextComparisonViewModel(NextComparisonUseCases(repository))
        advanceUntilIdle()
        val delayedList = CompletableDeferred<List<CarDetail>>()
        repository.onRead = { delayedList.await() }
        model.refresh()
        runCurrent()
        repository.onWrite = { car(revision = 4) }

        model.write(noteCommand()) {}
        runCurrent()
        assertEquals(4L, model.state.value.cars.single().revision)

        delayedList.complete(listOf(car(revision = 1)))
        advanceUntilIdle()
        assertEquals(4L, model.state.value.cars.single().revision)
    }

    private class FakeRepository : ComparisonRepository {
        override val isDemo = true
        override val requiresNewSession = MutableStateFlow(false)
        var cars = listOf(car(revision = 1))
        var onRead: (suspend () -> List<CarDetail>)? = null
        var onWrite: suspend (WriteAttempt) -> CarDetail? = { car(revision = 2) }
        val attempts = mutableListOf<WriteAttempt>()

        override suspend fun getCars(): List<CarDetail> = onRead?.invoke() ?: cars

        override suspend fun execute(attempt: WriteAttempt): CarDetail? {
            attempts += attempt
            return onWrite(attempt)
        }

        override suspend fun restartSession() {
            cars = emptyList()
            requiresNewSession.value = false
        }
    }

    companion object {
        private fun car(revision: Long) = CarDetail(mapOf("id" to "car-1", "revision" to revision))

        private fun noteCommand() = WriteCommand(
            "POST", "api/cars/car-1/notes", mapOf("title" to null, "text" to "Проверить документы"), "car-1",
        )

        private fun networkFailure() = ComparisonApiException(
            "network_error", "Не удалось получить ответ", uncertain = true,
        )
    }
}
