package ru.dedmos.dromprofit.data.next

import android.content.Context
import ru.dedmos.dromprofit.domain.next.ComparisonRepository

internal fun createNextRepository(context: Context): ComparisonRepository =
    networkComparisonRepository(context, nextDatabase(context))
