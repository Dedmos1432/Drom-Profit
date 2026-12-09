package ru.dedmos.dromprofit.presentation.screens.next.records

import androidx.compose.ui.graphics.Color
import ru.dedmos.dromprofit.domain.next.RecordData

internal enum class BodyCondition(val key: String, val label: String, val color: Color) {
    UNCHECKED("unchecked", "Не проверено", Color(0xFFE2E6EB)),
    ORIGINAL("original", "Без замечаний", Color(0xFF9CDA82)),
    REPAIR("repair", "Требуется ремонт / покраска", Color(0xFFFFBC73)),
    REPLACE("replace", "Требуется замена", Color(0xFFF58B91)),
    PAINTED("painted", "Окрашена", Color(0xFF83B9F5)),
    REPLACED("replaced", "Заменена", Color(0xFFBAA2E8)),
}

internal fun bodyConditions(status: String?, workKind: String?): List<BodyCondition> {
    val history = when (status) {
        "painted" -> BodyCondition.PAINTED
        "replaced" -> BodyCondition.REPLACED
        "original" -> BodyCondition.ORIGINAL
        else -> return listOf(BodyCondition.UNCHECKED)
    }
    val work = when (workKind) {
        "repair" -> BodyCondition.REPAIR
        "replace" -> BodyCondition.REPLACE
        else -> return listOf(history)
    }
    return if (history == BodyCondition.ORIGINAL) listOf(work) else listOf(history, work)
}

internal fun RecordData.conditions() = bodyConditions(text("status"), text("work_kind"))

internal fun toggleBodyCondition(draft: Map<String, String>, condition: BodyCondition): Map<String, String> {
    val status = draft["status"] ?: "unchecked"
    val work = draft["work_kind"].orEmpty()
    val selected = condition in bodyConditions(status, work)
    val (nextStatus, nextWork) = when (condition) {
        BodyCondition.UNCHECKED, BodyCondition.ORIGINAL -> condition.key to ""
        BodyCondition.REPAIR, BodyCondition.REPLACE ->
            (if (status == "unchecked") "original" else status) to (if (selected) "" else condition.key)
        BodyCondition.PAINTED, BodyCondition.REPLACED ->
            (if (selected) "original" else condition.key) to work
    }
    return draft + mapOf("status" to nextStatus, "work_kind" to nextWork)
}
