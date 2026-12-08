
package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.screens.next.records.confirmationTitle
import ru.dedmos.dromprofit.presentation.screens.next.records.carTitle
import ru.dedmos.dromprofit.presentation.screens.next.records.statusNames

@Composable
internal fun NextOperationDialog(
    plan: ConfirmationPlan,
    car: CarDetail?,
    command: WriteCommand?,
    removingCar: Boolean,
    pending: Boolean,
    error: String?,
    onConfirm: () -> Unit,
    onCancel: () -> Unit,
) {
    val nextStatus = inspectionStatus(command)
    val groups = remember(plan, car) { confirmationLosses(plan, car) }
    AlertDialog(
        onDismissRequest = onCancel,
        properties = DialogProperties(dismissOnBackPress = !pending, dismissOnClickOutside = !pending),
        title = {
            Text(
                when {
                    removingCar -> "Удалить автомобиль?"
                    nextStatus != null -> "Изменить результат проверки?"
                    else -> "Подтвердите изменение"
                },
            )
        },
        text = {
            Column(
                Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (removingCar) {
                    car?.let {
                        Text(carTitle(it), fontWeight = FontWeight.SemiBold)
                        val location = listOfNotNull(
                            it.characteristics.long("year")?.toString(),
                            it.characteristics.text("city"),
                        ).joinToString(" · ")
                        if (location.isNotBlank()) Text(location, style = MaterialTheme.typography.bodySmall)
                    }
                    Text("Автомобиль и все записи о нём будут удалены из сравнения. Восстановить их не получится.")
                } else {
                    nextStatus?.let { Text("Новый результат — $it", fontWeight = FontWeight.SemiBold) }
                }
                val visibleLosses = groups.filterNot { removingCar && it.item.text("kind") == "car" && car != null }
                if (visibleLosses.isNotEmpty()) Text("Будут удалены связанные сведения")
                visibleLosses.forEach { group ->
                    HorizontalDivider()
                    LossEntry(group.item)
                    group.related.forEach { related ->
                        LossEntry(related, linked = true, modifier = Modifier.padding(start = 12.dp))
                    }
                }
                if (!removingCar) {
                    val after = plan.afterTotal
                    if (after != null && after != plan.beforeTotal) {
                        Surface(
                            color = MaterialTheme.colorScheme.secondaryContainer,
                            shape = MaterialTheme.shapes.small,
                        ) {
                            Column(Modifier.fillMaxWidth().padding(12.dp)) {
                                Text("Итоговая стоимость", style = MaterialTheme.typography.bodySmall)
                                Text("${money(plan.beforeTotal)} → ${money(after)}", fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                }
                error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            }
        },
        confirmButton = {
            Button(
                enabled = !pending,
                onClick = onConfirm,
                colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
            ) {
                Text(
                    when {
                        pending -> "Выполняем…"
                        removingCar -> "Удалить"
                        nextStatus != null -> "Изменить статус"
                        else -> "Подтвердить"
                    },
                )
            }
        },
        dismissButton = { TextButton(enabled = !pending, onClick = onCancel) { Text("Отмена") } },
    )
}

@Composable
private fun LossEntry(item: RecordData, modifier: Modifier = Modifier, linked: Boolean = false) {
    val kind = item.text("kind")
    val title = confirmationTitle(item)
    val amount = item.long("amount")?.let(::money) ?: when (kind) {
        "expense" -> "Без суммы"
        "benefit" -> "Без оценки"
        else -> null
    }
    val detail = listOfNotNull(
        when (kind) {
            "expense" -> if (linked) "Связанный расход" else "Расход"
            "benefit" -> "Преимущество"
            else -> null
        },
        amount,
        "Не учитывается".takeIf { item["included"] == false },
    ).joinToString(" · ")
    Column(modifier, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(title, fontWeight = if (linked) FontWeight.Normal else FontWeight.SemiBold)
        if (detail.isNotBlank()) {
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private fun inspectionStatus(command: WriteCommand?): String? {
    val section = when (command?.path?.substringAfterLast('/')) {
        "accident-status" -> "accidents"
        "technical-status" -> "technical"
        "legal" -> "legal"
        "usage" -> "usage"
        else -> return null
    }
    return statusNames(section)[command.body?.get("status") as? String]
}

internal data class ConfirmationLoss(val item: RecordData, val related: List<RecordData> = emptyList())

internal fun confirmationLosses(plan: ConfirmationPlan, car: CarDetail?): List<ConfirmationLoss> {
    if (car == null || plan.revision != car.revision) return plan.items.map { ConfirmationLoss(it) }

    val itemsByKey = plan.items.associateBy { it.text("kind") to it.text("key") }
    val changedBodyPart = plan.items.singleOrNull { it.text("kind") == "body_part" }
    val childrenByParent = linkedMapOf<RecordData, MutableList<RecordData>>()
    val grouped = mutableSetOf<RecordData>()
    for (item in plan.items) {
        val id = item.text("key") ?: continue
        val parent = when (item.text("kind")) {
            "expense" -> {
                val expense = car.expenses.find { it.text("id") == id }
                expense?.text("technical_defect_id")?.let { itemsByKey["defect" to it] }
                    ?: expense?.text("body_part_id")?.let { itemsByKey["body_part" to it] }
            }
            "benefit" -> {
                val benefit = car.benefits.find { it.text("id") == id }
                when (benefit?.text("source_key")) {
                    "body_clear" -> changedBodyPart
                    "accidents_clear" -> itemsByKey["inspection" to "accidents"]
                        ?: itemsByKey["inspection" to "accident_status"]
                    "technical_clear" -> itemsByKey["inspection" to "technical"]
                        ?: itemsByKey["inspection" to "technical_status"]
                    "legal_clear" -> itemsByKey["inspection" to "legal"]
                    "usage_clear" -> itemsByKey["inspection" to "usage"]
                    else -> null
                }
            }
            else -> null
        }
        if (parent != null) {
            childrenByParent.getOrPut(parent, ::mutableListOf).add(item)
            grouped += item
        }
    }
    return plan.items.filterNot(grouped::contains).map { ConfirmationLoss(it, childrenByParent[it].orEmpty()) }
}
