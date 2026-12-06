package ru.dedmos.dromprofit.presentation.viewmodels

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.usecases.comparison.NextComparisonUseCases
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand
import javax.inject.Inject

internal data class NextDialog(val carId: String, val target: String)

internal data class NextComparisonState(
    val cars: List<CarDetail> = emptyList(),
    val loading: Boolean = true,
    val loadError: String? = null,
    val url: String = "",
    val importing: Boolean = false,
    val importError: String? = null,
    val importedCarId: String? = null,
    val dialog: NextDialog? = null,
    val pending: Boolean = false,
    val writeError: String? = null,
    val confirmation: ConfirmationPlan? = null,
    val confirmationCommand: WriteCommand? = null,
)

@HiltViewModel
internal class NextComparisonViewModel @Inject constructor(
    private val useCases: NextComparisonUseCases,
) : ViewModel() {
    private val current = MutableStateFlow(NextComparisonState())
    val state = current.asStateFlow()
    val isDemo get() = useCases.isDemo
    val requiresNewSession = useCases.requiresNewSession
    private var loading = false
    private var importAttempt: WriteAttempt? = null
    private var retryAttempt: WriteAttempt? = null
    private var confirmationAttempt: WriteAttempt? = null
    private var completion: (() -> Unit)? = null
    private val removedCars = mutableSetOf<String>()

    init { refresh() }

    fun setUrl(value: String) {
        current.update { it.copy(url = value.take(2048), importError = null) }
    }

    fun refresh() {
        if (loading || current.value.pending || current.value.importing) return
        loading = true
        viewModelScope.launch {
            current.update { it.copy(loading = true, loadError = null) }
            try {
                val cars = useCases.load()
                current.update { it.copy(cars = merge(cars, it.cars), loading = false) }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                current.update { it.copy(loading = false, loadError = message(error)) }
            } finally {
                loading = false
            }
        }
    }

    fun importCar() {
        val value = current.value
        if (value.importing || value.loading || value.pending || value.url.isBlank() ||
            (value.cars.isEmpty() && value.loadError != null)
        ) return
        val command = WriteCommand("POST", "api/cars/import", mapOf("url" to value.url.trim()))
        val attempt = importAttempt?.takeIf { it.command == command } ?: WriteAttempt(command)
        current.update { it.copy(importing = true, importError = null, importedCarId = null) }
        viewModelScope.launch {
            try {
                checkReplay(attempt)
                val car = checkNotNull(useCases.execute(attempt))
                replace(car)
                importAttempt = null
                current.update { it.copy(url = "", importedCarId = car.id) }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                importAttempt = attempt.takeIf { uncertain(error) }
                current.update { it.copy(importError = importMessage(error)) }
            } finally {
                current.update { it.copy(importing = false) }
            }
        }
    }

    fun open(car: CarDetail, target: String) {
        if (current.value.pending || current.value.confirmation != null) return
        clearWrite()
        current.update { it.copy(dialog = NextDialog(car.id, target)) }
        if (target == "remove") {
            write(WriteCommand("DELETE", "api/cars/${car.id}", carId = car.id), ::close)
        }
    }

    fun close() {
        if (current.value.pending || current.value.confirmation != null) return
        clearWrite()
        current.update { it.copy(dialog = null) }
    }

    fun write(command: WriteCommand, onSuccess: () -> Unit) {
        if (current.value.pending || current.value.confirmation != null) return
        val car = current.value.cars.find { it.id == command.carId }
        val attempt = retryAttempt?.takeIf { it.command == command }
            ?: WriteAttempt(command, revision = car?.revision)
        completion = onSuccess
        runWrite(attempt)
    }

    fun confirm() {
        val plan = current.value.confirmation ?: return
        val original = confirmationAttempt ?: return
        val attempt = retryAttempt?.takeIf { it.confirmationToken == plan.token }
            ?: WriteAttempt(original.command, revision = plan.revision, confirmationToken = plan.token)
        runWrite(attempt)
    }

    fun cancelConfirmation() {
        if (current.value.pending) return
        clearWrite()
        current.update { state ->
            if (state.dialog?.target == "remove") state.copy(dialog = null) else state
        }
    }

    fun consumeImport(carId: String) {
        current.update { state ->
            if (state.importedCarId == carId) state.copy(importedCarId = null) else state
        }
    }

    fun restart() {
        if (current.value.pending || current.value.importing || loading) return
        current.update { it.copy(pending = true, writeError = null) }
        viewModelScope.launch {
            try {
                useCases.restartSession()
                clearWrite()
                importAttempt = null
                removedCars.clear()
                current.update { NextComparisonState(loading = false) }
                refresh()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                current.update { it.copy(writeError = message(error), pending = false) }
            }
        }
    }

    private fun runWrite(attempt: WriteAttempt) {
        if (current.value.pending) return
        current.update { it.copy(pending = true, writeError = null) }
        viewModelScope.launch {
            try {
                checkReplay(attempt)
                val result = useCases.execute(attempt)
                if (result != null) replace(result)
                else if (attempt.command.carId != null) {
                    removedCars += attempt.command.carId
                    current.update { state ->
                        state.copy(cars = state.cars.filterNot { it.id == attempt.command.carId })
                    }
                }
                val done = completion
                clearWrite()
                current.update { it.copy(pending = false) }
                done?.invoke()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val problem = error as? ComparisonApiException
                if (problem?.confirmation != null) {
                    confirmationAttempt = attempt
                    retryAttempt = null
                    current.update {
                        it.copy(confirmation = problem.confirmation, confirmationCommand = attempt.command)
                    }
                } else {
                    retryAttempt = attempt.takeIf { uncertain(error) }
                    if (problem?.code in listOf("revision_conflict", "replay_invalidated", "replay_expired")) {
                        confirmationAttempt = null
                        current.update { it.copy(confirmation = null, confirmationCommand = null) }
                        try {
                            val cars = useCases.load()
                            current.update { it.copy(cars = merge(cars, it.cars)) }
                        } catch (cancel: CancellationException) {
                            throw cancel
                        } catch (_: Exception) { }
                    }
                    current.update { it.copy(writeError = message(error)) }
                }
            } finally {
                current.update { it.copy(pending = false) }
            }
        }
    }

    private fun replace(car: CarDetail) = current.update { state ->
        val previous = state.cars.find { it.id == car.id }
        if (previous != null && previous.revision > car.revision) state
        else state.copy(cars = if (previous == null) state.cars + car else state.cars.map { if (it.id == car.id) car else it })
    }

    private fun merge(loaded: List<CarDetail>, previous: List<CarDetail>): List<CarDetail> {
        val known = previous.associateBy(CarDetail::id)
        return loaded.filterNot { it.id in removedCars }.map { car ->
            known[car.id]?.takeIf { it.revision > car.revision } ?: car
        }
    }

    private fun clearWrite() {
        retryAttempt = null
        confirmationAttempt = null
        completion = null
        current.update { it.copy(writeError = null, confirmation = null, confirmationCommand = null) }
    }

    private fun checkReplay(attempt: WriteAttempt) {
        if (System.currentTimeMillis() - attempt.startedAt >= 86_400_000L) {
            throw ComparisonApiException("replay_expired", "Срок повтора истёк. Обновите данные и проверьте значения.")
        }
    }

    private fun uncertain(error: Exception): Boolean =
        error is ComparisonApiException && (error.uncertain || error.code == "operation_in_progress" || (error.status ?: 0) >= 500)

    private fun message(error: Exception): String = when ((error as? ComparisonApiException)?.code) {
        "revision_conflict", "replay_invalidated" -> "Данные изменились. Проверьте обновлённые сведения и повторите действие."
        "operation_in_progress" -> "Запрос ещё выполняется. Повторите позже."
        else -> error.message ?: "Не удалось связаться с сервером. Повторите попытку."
    }

    private fun importMessage(error: Exception): String {
        val problem = error as? ComparisonApiException
        val text = when (problem?.code) {
            "invalid_url" -> "Укажите корректную ссылку на объявление."
            "unsupported_source" -> "Укажите ссылку на объявление Дрома."
            "duplicate_listing" -> "Этот автомобиль уже добавлен в сравнение."
            "missing_price" -> "Не удалось получить цену автомобиля из объявления."
            "listing_unavailable", "source_forbidden", "source_invalid_response", "source_identity_mismatch" ->
                "Не удалось получить данные объявления. Проверьте ссылку."
            "source_rate_limited" -> "Источник временно ограничил загрузку объявлений."
            else -> message(error)
        }
        return if (problem?.retryAfter != null) "$text Повторите через ${problem.retryAfter} сек." else text
    }
}
