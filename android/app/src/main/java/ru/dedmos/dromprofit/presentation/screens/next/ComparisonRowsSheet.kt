package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp

internal enum class ComparisonRow(
    val label: String,
    val parent: ComparisonRow? = null,
    val field: String? = null,
) {
    DESCRIPTION("Описание"),
    REPORT("Отчёт"),
    RECORDS("Записи"),
    NOTES("Заметки"),
    NOTE_TEXTS("Текстовые заметки", NOTES),
    ECONOMY("Итоговая стоимость"),
    LISTING_PRICE("Цена объявления", ECONOMY),
    MARKET_VALUATION("Рыночная оценка Дрома", ECONOMY),
    AGREED_PRICE("Цена после переговоров", ECONOMY),
    EXPENSES("Необходимые вложения", ECONOMY),
    BENEFITS("Ценность преимуществ", ECONOMY),
    ACQUISITION_COST("Затраты на приобретение", ECONOMY),
    TARGET_PRICE("Ориентир для торга", ECONOMY),
    TARGET_GAP("Разница с ориентиром для торга", ECONOMY),
    MILEAGE("Пробег", field = "mileage_km"),
    OWNER_COUNT("Количество владельцев", field = "owner_count"),
    ACCIDENTS("ДТП"),
    LEGAL("Юридическая информация"),
    USAGE("История эксплуатации"),
    BODY("Состояние кузова"),
    TECHNICAL("Техническое состояние"),
    FEATURES("Дополнительные характеристики"),
    BODY_TYPE("Тип кузова", FEATURES, "body_type"),
    TRIM("Комплектация", FEATURES, "trim"),
    SUNROOF("Люк", FEATURES, "sunroof"),
    STEERING_SIDE("Расположение руля", FEATURES, "steering_side"),
    FUEL_TYPE("Тип двигателя", FEATURES, "fuel_type"),
    ENGINE_VOLUME("Объём двигателя", FEATURES, "engine_volume_l"),
    POWER("Мощность двигателя", FEATURES, "power_hp"),
    TRANSMISSION("Коробка передач", FEATURES, "transmission"),
    DRIVE_TYPE("Привод", FEATURES, "drive_type"),
}

@Stable
internal class ComparisonRowExpansion(
    collapsed: List<String> = listOf(ComparisonRow.FEATURES.name),
    detailed: List<String> = emptyList(),
) {
    private var collapsedRows by mutableStateOf(collapsed)
    private var detailedRows by mutableStateOf(detailed)

    val allCollapsed: Boolean get() = collapsedRows.size == ComparisonRow.entries.size
    val allExpanded: Boolean get() = collapsedRows.isEmpty() && detailedRows.containsAll(summaryRows)

    fun isExpanded(row: ComparisonRow): Boolean = row.name !in collapsedRows
    fun isDetailed(row: ComparisonRow): Boolean = row.name in detailedRows

    fun toggle(row: ComparisonRow) {
        collapsedRows = if (isExpanded(row)) collapsedRows + row.name else collapsedRows - row.name
    }

    fun toggleDetails(row: ComparisonRow) {
        detailedRows = if (isDetailed(row)) detailedRows - row.name else detailedRows + row.name
    }

    fun collapseAll() {
        collapsedRows = ComparisonRow.entries.map { it.name }
    }

    fun expandAll() {
        collapsedRows = emptyList()
        detailedRows = summaryRows
    }

    companion object {
        private val summaryRows = listOf(ComparisonRow.NOTES.name, ComparisonRow.ECONOMY.name)
        val Saver = listSaver<ComparisonRowExpansion, ArrayList<String>>(
            save = { listOf(ArrayList(it.collapsedRows), ArrayList(it.detailedRows)) },
            restore = { ComparisonRowExpansion(it[0], it[1]) },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ComparisonRowsSheet(
    headerExpanded: Boolean,
    hiddenRows: List<String>,
    expansion: ComparisonRowExpansion,
    onHeaderChange: (Boolean) -> Unit,
    onToggleRow: (ComparisonRow) -> Unit,
    onShowAll: () -> Unit,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
            Text(
                "Строки сравнения",
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.semantics { heading() },
            )
            Row(
                Modifier.fillMaxWidth().heightIn(min = 56.dp)
                    .toggleable(headerExpanded, role = Role.Switch, onValueChange = onHeaderChange),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Подробная шапка", Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge)
                Switch(checked = headerExpanded, onCheckedChange = null)
            }
            FlowRow {
                TextButton(
                    onClick = {
                        onHeaderChange(false)
                        expansion.collapseAll()
                    },
                    enabled = headerExpanded || !expansion.allCollapsed,
                ) { Text("Свернуть всё") }
                TextButton(
                    onClick = {
                        onHeaderChange(true)
                        expansion.expandAll()
                    },
                    enabled = !headerExpanded || !expansion.allExpanded,
                ) { Text("Развернуть всё") }
                if (hiddenRows.isNotEmpty()) {
                    TextButton(onClick = onShowAll) { Text("Показать все строки") }
                }
            }
            HorizontalDivider()
            val availableRows = ComparisonRow.entries.filter { it.parent?.name !in hiddenRows }
            LazyColumn(contentPadding = PaddingValues(bottom = 12.dp)) {
                items(availableRows, key = { it.name }) { row ->
                    val visible = row.name !in hiddenRows
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = 48.dp)
                            .toggleable(visible, role = Role.Checkbox, onValueChange = { onToggleRow(row) })
                            .padding(start = if (row.parent != null) 20.dp else 0.dp, end = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Checkbox(checked = visible, onCheckedChange = null)
                        Text(row.label, style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }
    }
}
