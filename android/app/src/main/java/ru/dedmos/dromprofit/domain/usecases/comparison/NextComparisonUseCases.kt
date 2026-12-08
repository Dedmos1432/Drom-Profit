package ru.dedmos.dromprofit.domain.usecases.comparison

import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.next.WriteAttempt

class NextComparisonUseCases(private val repository: ComparisonRepository) {
    val isDemo get() = repository.isDemo
    val requiresNewSession get() = repository.requiresNewSession
    suspend fun load() = repository.getCars()
    suspend fun car(id: String) = repository.getCar(id)
    suspend fun execute(attempt: WriteAttempt) = repository.execute(attempt)
    suspend fun restartSession() = repository.restartSession()
}
