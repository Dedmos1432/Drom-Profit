package ru.dedmos.dromprofit.data.next

import android.content.Context
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.domain.next.ComparisonRepository

internal fun createNextRepository(context: Context): ComparisonRepository {
    val database = nextDatabase(context)
    return if (BuildConfig.DROM_PROFIT_API_BASE_URL.isBlank()) {
        DemoComparisonRepository(context.assets, database.snapshots(), BuildConfig.DROM_PROFIT_DEMO_SCENARIO)
    } else networkComparisonRepository(context, database)
}
