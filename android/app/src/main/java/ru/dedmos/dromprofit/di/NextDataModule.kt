package ru.dedmos.dromprofit.di

import android.content.Context
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import ru.dedmos.dromprofit.data.next.createNextRepository
import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.usecases.comparison.NextComparisonUseCases
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
internal object NextDataModule {
    @Provides
    @Singleton
    fun comparisonRepository(@ApplicationContext context: Context): ComparisonRepository = createNextRepository(context)

    @Provides
    fun comparisonUseCases(repository: ComparisonRepository): NextComparisonUseCases = NextComparisonUseCases(repository)
}
