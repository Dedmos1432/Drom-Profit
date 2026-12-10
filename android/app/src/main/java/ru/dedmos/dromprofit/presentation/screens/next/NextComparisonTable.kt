
package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ArrowOutward
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material.icons.outlined.KeyboardArrowUp
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material3.AssistChip
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.presentation.components.VehiclePhoto
import ru.dedmos.dromprofit.presentation.screens.next.records.NextBodyDiagram
import ru.dedmos.dromprofit.presentation.screens.next.records.carTitle
import ru.dedmos.dromprofit.presentation.screens.next.records.differenceLabel
import ru.dedmos.dromprofit.presentation.screens.next.records.negotiationPrices
import ru.dedmos.dromprofit.presentation.screens.next.records.legalLossNames
import ru.dedmos.dromprofit.presentation.screens.next.records.usageLossNames
import ru.dedmos.dromprofit.presentation.screens.next.records.nextCharacteristic
import ru.dedmos.dromprofit.presentation.screens.next.records.nextNumber
import ru.dedmos.dromprofit.presentation.ui.theme.ActionBackground
import ru.dedmos.dromprofit.presentation.ui.theme.ActionText
import ru.dedmos.dromprofit.presentation.ui.theme.DisabledBackground
import ru.dedmos.dromprofit.presentation.ui.theme.Divider
import ru.dedmos.dromprofit.presentation.ui.theme.ErrorBackground
import ru.dedmos.dromprofit.presentation.ui.theme.ErrorText
import ru.dedmos.dromprofit.presentation.ui.theme.LinkBlue
import ru.dedmos.dromprofit.presentation.ui.theme.SuccessBackground
import ru.dedmos.dromprofit.presentation.ui.theme.SuccessText
import ru.dedmos.dromprofit.presentation.ui.theme.TextSecondary as Muted
import ru.dedmos.dromprofit.presentation.ui.theme.WarningBackground
import ru.dedmos.dromprofit.presentation.ui.theme.WarningText

private val LabelsBackground = Color(0xFFF6F7F9)
private val DetailBackground = Color(0xFFF0F6FC)

internal fun money(value: Long?): String = value?.let { "${nextNumber(it)} ₽" } ?: "Нет данных"

@Composable
internal fun NextComparisonTable(
    cars: List<CarDetail>,
    importedCarId: String?,
    modifier: Modifier,
    headerExpanded: Boolean,
    hiddenRows: List<String>,
    expansion: ComparisonRowExpansion,
    onToggleHeader: () -> Unit,
    onShowRows: () -> Unit,
    open: (CarDetail, String) -> Unit,
) {
    val horizontal = rememberScrollState()
    val shortcuts = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current
    BoxWithConstraints(modifier.fillMaxWidth()) {
        val labelWidth = (maxWidth * 0.30f).coerceIn(96.dp, 160.dp)
        val available = (maxWidth - labelWidth).coerceAtLeast(1.dp)
        val visibleColumns = (available / 156.dp).toInt().coerceAtLeast(2).coerceAtMost(cars.size)
        val minimumColumnWidth = if (density.fontScale > 1.2f) 160.dp else 124.dp
        val columnWidth = (available / visibleColumns).coerceAtLeast(minimumColumnWidth)
        val columnWidthPx = with(density) { columnWidth.roundToPx() }
        val compactHeight = maxHeight < 280.dp
        val showShortcuts = !compactHeight && columnWidth * cars.size > available + 1.dp

        LaunchedEffect(importedCarId, columnWidthPx) {
            val index = cars.indexOfFirst { it.id == importedCarId }
            if (index >= 0) {
                snapshotFlow { horizontal.maxValue }.first { it != Int.MAX_VALUE }
                horizontal.animateScrollTo(columnWidthPx * index)
                if (showShortcuts) shortcuts.scrollToItem(index)
            }
        }
        Column(Modifier.fillMaxWidth()) {
            if (showShortcuts) {
                LazyRow(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 6.dp)
                        .semantics { contentDescription = "Переход к автомобилю" },
                    state = shortcuts,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    itemsIndexed(cars, key = { _, car -> car.id }) { index, car ->
                        AssistChip(
                            modifier = Modifier.heightIn(min = 48.dp),
                            onClick = { scope.launch { horizontal.animateScrollTo(columnWidthPx * index) } },
                            label = { Text(carTitle(car), maxLines = 1) },
                        )
                    }
                }
            }
            OutlinedCard(
                modifier = Modifier.fillMaxWidth().weight(1f),
                shape = MaterialTheme.shapes.large,
            ) {
                Column(Modifier.fillMaxWidth()) {
                    val grid = ComparisonColumns(cars, horizontal, labelWidth, columnWidth, hiddenRows, expansion)
                    grid.GridLine(
                        "Автомобили",
                        header = true,
                        expanded = headerExpanded,
                        toggle = onToggleHeader,
                    ) { car ->
                        CarColumnHeader(car, headerExpanded, compactHeight, open)
                    }
                    grid.ComparisonRows(open, onShowRows)
                }
            }
        }
    }
}

private data class ComparisonColumns(
    val cars: List<CarDetail>,
    val horizontal: ScrollState,
    val labelWidth: Dp,
    val carWidth: Dp,
    val hiddenRows: List<String>,
    val expansion: ComparisonRowExpansion,
) {
    fun isVisible(row: ComparisonRow): Boolean = row.name !in hiddenRows
    fun isExpanded(row: ComparisonRow): Boolean = isVisible(row) && expansion.isExpanded(row)
}

@Composable
private fun CarColumnHeader(
    car: CarDetail,
    expanded: Boolean,
    compactHeight: Boolean,
    open: (CarDetail, String) -> Unit,
) {
    val uri = LocalUriHandler.current
    if (!expanded) {
        CellLink(carTitle(car), prominent = true) { safeOpen(car.listing.text("listing_url"), uri::openUri) }
        return
    }
    var menu by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth()) {
        VehiclePhoto(
            imageUrl = car.listing.text("image_url"),
            modifier = Modifier.fillMaxWidth().height(if (compactHeight) 52.dp else 76.dp)
                .clip(MaterialTheme.shapes.small),
            contentDescription = carTitle(car),
        )
        Box(Modifier.align(Alignment.TopEnd)) {
            IconButton(onClick = { menu = true }) {
                Surface(
                    shape = RoundedCornerShape(50),
                    color = MaterialTheme.colorScheme.surface,
                    shadowElevation = 1.dp,
                ) {
                    Icon(
                        Icons.Outlined.MoreVert,
                        contentDescription = "Действия для ${carTitle(car)}",
                        modifier = Modifier.padding(5.dp).size(18.dp),
                    )
                }
            }
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                DropdownMenuItem(
                    text = { Text("Открыть объявление") },
                    leadingIcon = { Icon(Icons.Outlined.ArrowOutward, contentDescription = null) },
                    onClick = {
                        menu = false
                        safeOpen(car.listing.text("listing_url"), uri::openUri)
                    },
                )
                DropdownMenuItem(
                    text = { Text("Удалить автомобиль", color = MaterialTheme.colorScheme.error) },
                    leadingIcon = {
                        Icon(Icons.Outlined.DeleteOutline, contentDescription = null, tint = MaterialTheme.colorScheme.error)
                    },
                    onClick = {
                        menu = false
                        open(car, "remove")
                    },
                )
            }
        }
    }
    CellLink(carTitle(car), prominent = true) {
        safeOpen(car.listing.text("listing_url"), uri::openUri)
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        CellLink(car.characteristics.long("year")?.toString() ?: "+ Год", compact = true) {
            open(car, "overrides/year")
        }
        CellLink(car.characteristics.text("city") ?: "+ Город", compact = true) {
            open(car, "overrides/city")
        }
    }
}


@Composable
private fun ComparisonColumns.ComparisonRows(open: (CarDetail, String) -> Unit, onShowRows: () -> Unit) {
    val uri = LocalUriHandler.current
    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState())) {
        if (ComparisonRow.entries.none { it.parent == null && isVisible(it) }) {
            TextButton(onClick = onShowRows, modifier = Modifier.padding(8.dp)) { Text("Показать скрытые строки") }
        }
        GridLine(ComparisonRow.DESCRIPTION) { car ->
            if (car.listing.text("description_status") == "available") CellLink("Читать описание") { open(car, "description") }
            else Text(if (car.listing.text("description_status") == "absent") "Нет описания" else "Описание недоступно", color = Muted)
        }
        GridLine(ComparisonRow.REPORT) { car ->
            car.reportUrl?.let { url ->
                OutlinedButton(onClick = { safeOpen(url, uri::openUri) },
                    contentPadding = PaddingValues(horizontal = 8.dp)) { Text("Открыть отчёт") }
            }
            CellLink(if (car.reportUrl == null) "+ Добавить ссылку" else "Управлять ссылкой") {
                open(car, "report")
            }
        }
        GridLine(ComparisonRow.RECORDS) { car ->
            val modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)
            val padding = PaddingValues(horizontal = 8.dp, vertical = 6.dp)
            val action = { open(car, "all") }
            if (car.hasUserRecords) {
                OutlinedButton(onClick = action, modifier = modifier, contentPadding = padding) {
                    Text("Все записи", textAlign = TextAlign.Center)
                }
            } else {
                Button(onClick = action, modifier = modifier, contentPadding = padding) {
                    Text("Добавить информацию", textAlign = TextAlign.Center)
                }
            }
        }
        GridLine(ComparisonRow.NOTES, detailsLabel = "Тексты заметок") { car ->
            CellLink(if (car.notes.isEmpty()) "+ Заметка" else "Текстовые (${car.notes.size})") {
                open(car, if (car.notes.isEmpty()) "notes/new" else "notes")
            }
        }
        if (isExpanded(ComparisonRow.NOTES) && expansion.isDetailed(ComparisonRow.NOTES)) GridLine(ComparisonRow.NOTE_TEXTS) { car ->
            if (car.notes.isEmpty()) Text("Нет заметок", color = Muted)
            car.notes.forEach { note -> Column(Modifier.clickable { open(car, "notes/${note.text("id")}") }.padding(vertical = 4.dp)) {
                note.text("title")?.let { Text(it, fontWeight = FontWeight.Medium) }
                Text(note.text("text").orEmpty())
            } }
        }
        GridLine(ComparisonRow.ECONOMY, detailsLabel = "Детали стоимости") { car ->
            Text(money(car.economy.long("comparison_total")), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            EconomyPill(expensePill(car), true) { open(car, "expenses") }
            EconomyPill(benefitPill(car), false) { open(car, "benefits") }
            if ((car.economy.long("comparison_total") ?: 0L) < 0) Text("Персональная ценность преимуществ превышает затраты на приобретение", style = MaterialTheme.typography.bodySmall, color = Muted)
        }
        if (isExpanded(ComparisonRow.ECONOMY) && expansion.isDetailed(ComparisonRow.ECONOMY)) {
            GridLine(ComparisonRow.LISTING_PRICE) { Text(money(it.economy.long("listing_price"))) }
            GridLine(ComparisonRow.MARKET_VALUATION) { Text(money(it.listing.long("market_valuation"))) }
            GridLine(ComparisonRow.AGREED_PRICE) { car ->
                val price = car.negotiationPrices().agreedPrice
                CellLink(price?.let(::money) ?: "+ Указать") { open(car, "bargain") }
            }
            GridLine(ComparisonRow.EXPENSES) { car ->
                EconomyPill(expensePill(car), true) { open(car, "expenses") }
            }
            GridLine(ComparisonRow.BENEFITS) { car ->
                EconomyPill(benefitPill(car), false) { open(car, "benefits") }
            }
            GridLine(ComparisonRow.ACQUISITION_COST) {
                Text(money(it.economy.long("acquisition_cost")), fontWeight = FontWeight.Bold)
            }
            GridLine(ComparisonRow.TARGET_PRICE) { car ->
                val prices = car.negotiationPrices()
                val label = when {
                    prices.targetPrice == null -> "Нет данных"
                    prices.targetPrice <= 0L -> "Нет положительного ориентира"
                    else -> money(prices.targetPrice)
                }
                CellLink(label, color = ActionText) { open(car, "bargain") }
                if (prices.isProvisional) {
                    Text("Предварительно", style = MaterialTheme.typography.bodySmall, color = ActionText)
                }
            }
            GridLine(ComparisonRow.TARGET_GAP) { car ->
                val difference = car.negotiationPrices().difference
                if (difference == null) Text("—", color = Muted)
                else {
                    Text(
                        if (difference > 0L) "+${money(difference)}" else money(difference),
                        fontWeight = FontWeight.SemiBold,
                        color = if (difference < 0L) SuccessText else MaterialTheme.colorScheme.onSurface,
                    )
                    Text(differenceLabel(difference), style = MaterialTheme.typography.bodySmall, color = Muted)
                }
            }
        }
        CharacteristicRow(ComparisonRow.MILEAGE, open)
        CharacteristicRow(ComparisonRow.OWNER_COUNT, open)
        GridLine(ComparisonRow.ACCIDENTS) { car -> StatusCell(car.accidentStatus, car.accidents, true) { open(car, "accidents") } }
        GridLine(ComparisonRow.LEGAL) { car -> CategoryCell(car.legal, legalLossNames, "Нет рисков", "danger") { open(car, "legal") } }
        GridLine(ComparisonRow.USAGE) { car -> CategoryCell(car.usage, usageLossNames, "Не выявлены", "warning") { open(car, "usage") } }
        GridLine(ComparisonRow.BODY) { car ->
            Row(
                Modifier.fillMaxWidth().clickable { open(car, "body") },
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                NextBodyDiagram(car.bodyParts, Modifier.width(32.dp).height(72.dp), compact = true)
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    val summary = car.bodySummary
                    val count = summary.long("checked_count") ?: 0L
                    if (count == 0L) Tag("Не проверено")
                    else {
                        val tags = listOf(
                            Triple("painted_count", "Окрашены", "info"),
                            Triple("replaced_count", "Заменены", "purple"),
                            Triple("repair_count", "Ремонт", "warning"),
                            Triple("replacement_required_count", "Замена", "danger"),
                        )
                        tags.forEach { (key, label, tone) ->
                            val value = summary.long(key) ?: 0L
                            if (value > 0) Tag("$label · $value", tone)
                        }
                        if (summary.flag("all_clear")) Tag("Без замечаний", "positive")
                        Text("Проверено $count из 13", style = MaterialTheme.typography.bodySmall, color = Muted)
                    }
                }
            }
        }
        GridLine(ComparisonRow.TECHNICAL) { car -> StatusCell(car.technicalStatus, car.defects, false) { open(car, "technical") } }
        GridLine(ComparisonRow.FEATURES) { }
        if (isExpanded(ComparisonRow.FEATURES)) {
            ComparisonRow.entries.filter { it.parent == ComparisonRow.FEATURES }.forEach { CharacteristicRow(it, open) }
        }
    }
}

@Composable
private fun ComparisonColumns.GridLine(
    row: ComparisonRow,
    detailsLabel: String? = null,
    content: @Composable ColumnScope.(CarDetail) -> Unit,
) {
    if (!isVisible(row)) return
    val expanded = expansion.isExpanded(row)
    val detailed = expansion.isDetailed(row)
    GridLine(
        label = row.label,
        detail = row.parent != null,
        highlighted = row == ComparisonRow.TARGET_PRICE || expanded && detailed,
        expanded = expanded,
        toggle = { expansion.toggle(row) },
        showCells = expanded,
        detailAction = if (expanded && detailsLabel != null) {
            {
                Box(
                    Modifier.fillMaxWidth().heightIn(min = 48.dp)
                        .semantics { stateDescription = if (detailed) "Детали раскрыты" else "Детали свёрнуты" }
                        .clickable(role = Role.Button) { expansion.toggleDetails(row) },
                    contentAlignment = Alignment.CenterStart,
                ) {
                    Text(detailsLabel, color = LinkBlue, style = MaterialTheme.typography.labelSmall)
                }
            }
        } else null,
        content = content,
    )
}

@Composable
private fun ComparisonColumns.GridLine(
    label: String,
    header: Boolean = false,
    detail: Boolean = false,
    highlighted: Boolean = false,
    expanded: Boolean,
    toggle: () -> Unit,
    showCells: Boolean = true,
    detailAction: (@Composable () -> Unit)? = null,
    content: @Composable ColumnScope.(CarDetail) -> Unit,
) {
    val color = when {
        highlighted -> ActionBackground
        !expanded -> LabelsBackground
        detail -> DetailBackground
        else -> MaterialTheme.colorScheme.surface
    }
    val labelColor = if (detail || highlighted) color else LabelsBackground
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).background(color)) {
        Column(
            Modifier.width(labelWidth).fillMaxHeight().background(labelColor),
            verticalArrangement = Arrangement.Center,
        ) {
            Column(
                Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    .semantics { stateDescription = if (expanded) "Развёрнуто" else "Свёрнуто" }
                    .clickable(
                        role = Role.Button,
                        onClickLabel = if (expanded) "Свернуть" else "Развернуть",
                        onClick = toggle,
                    ).padding(horizontal = 8.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.Center,
            ) {
                Text(
                    label,
                    fontWeight = if (header || highlighted) FontWeight.SemiBold else FontWeight.Medium,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (header || highlighted) ActionText else MaterialTheme.colorScheme.onSurface,
                    modifier = if (header) Modifier.semantics { heading() } else Modifier,
                )
                Icon(
                    if (expanded) Icons.Outlined.KeyboardArrowUp else Icons.Outlined.KeyboardArrowDown,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                    tint = LinkBlue,
                )
            }
            if (detailAction != null) Box(Modifier.padding(horizontal = 8.dp)) { detailAction() }
        }
        Row(Modifier.weight(1f).horizontalScroll(horizontal)) {
            cars.forEach { car ->
                key(car.id) {
                    Row(Modifier.width(carWidth).fillMaxHeight()) {
                        Box(Modifier.width(1.dp).fillMaxHeight().background(Divider))
                        Column(
                            Modifier.weight(1f).fillMaxHeight().padding(horizontal = 7.dp, vertical = 5.dp),
                            verticalArrangement = Arrangement.spacedBy(3.dp),
                        ) {
                            if (showCells) {
                                ProvideTextStyle(MaterialTheme.typography.bodyMedium) { content(car) }
                            }
                        }
                    }
                }
            }
        }
    }
    HorizontalDivider(color = Divider)
}

@Composable
private fun ComparisonColumns.CharacteristicRow(
    row: ComparisonRow,
    open: (CarDetail, String) -> Unit,
) {
    val field = requireNotNull(row.field)
    GridLine(row) { car ->
        val overridden = car.overrides.any { it.text("field") == field }
        val original = car.listing.record("characteristics")[field]
        val effective = car.characteristics[field]
        if (overridden && original != null) {
            Text(
                nextCharacteristic(field, original),
                color = Muted,
                style = MaterialTheme.typography.bodySmall,
                textDecoration = TextDecoration.LineThrough,
            )
        }
        CellLink(
            text = if (effective == null) "+ Указать" else nextCharacteristic(field, effective),
            color = if (overridden || effective == null) ActionText else MaterialTheme.colorScheme.onSurface,
        ) { open(car, "overrides/$field") }
    }
}

internal data class EconomyPillText(val label: String, val detail: String? = null)

internal fun expensePill(car: CarDetail): EconomyPillText {
    val economy = car.economy
    val count = economy.long("expense_count") ?: 0L
    val included = economy.long("included_expense_count") ?: 0L
    val unpriced = economy.long("unpriced_expense_count") ?: 0L
    val amount = economy.long("red_tag_amount")
    return when {
        count == 0L -> EconomyPillText("+ Расходы")
        included == 0L -> EconomyPillText("Расходы")
        included == unpriced -> EconomyPillText("Оценить расходы")
        else -> EconomyPillText(
            if (amount != null && amount > 0L) "+${money(amount)}" else money(amount),
            "$unpriced не оценено".takeIf { unpriced > 0L },
        )
    }
}

internal fun benefitPill(car: CarDetail): EconomyPillText = when {
    car.economy.long("benefit_count") == 0L -> EconomyPillText("+ Преимущества")
    car.benefits.none { it.flag("included") && it.long("amount") != null } -> EconomyPillText("Преимущества")
    else -> EconomyPillText(money(car.economy.long("green_tag_amount")))
}

@Composable
private fun EconomyPill(text: EconomyPillText, expense: Boolean, open: () -> Unit) {
    val contentColor = if (expense) ErrorText else SuccessText
    Surface(
        onClick = open,
        modifier = Modifier.heightIn(min = 48.dp),
        color = contentColor.copy(alpha = 0.12f),
        shape = MaterialTheme.shapes.small,
    ) {
        Column(
            Modifier.padding(horizontal = 8.dp, vertical = 5.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(text.label, color = contentColor, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelMedium)
            text.detail?.let { Text(it, color = contentColor, textAlign = TextAlign.Center, style = MaterialTheme.typography.labelSmall) }
        }
    }
}

@Composable
private fun CellLink(
    text: String,
    prominent: Boolean = false,
    compact: Boolean = false,
    color: Color = LinkBlue,
    onClick: () -> Unit,
) {
    val style = when {
        prominent -> MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold)
        compact -> MaterialTheme.typography.bodySmall
        else -> MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium)
    }
    val target = Modifier.clickable(role = Role.Button, onClick = onClick)
        .heightIn(min = if (compact) 36.dp else 48.dp)
    Box(if (compact) target else target.fillMaxWidth(), contentAlignment = Alignment.CenterStart) {
        Text(text, color = color, style = style)
    }
}

@Composable
private fun StatusCell(status: String, entries: List<RecordData>, accidents: Boolean, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 48.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        when (status) {
            "unchecked" -> Tag("Не проверено")
            "clear" -> Tag(if (accidents) "Не обнаружены" else "Без замечаний", "positive")
            else -> for ((severity, label) in listOf("critical" to "Критичные", "moderate" to "Средние", "minor" to "Некритичные", "unknown" to "Без оценки")) {
                val count = entries.count { it.text("severity") == severity }
                if (count > 0) Tag("$label · $count", if (severity == "critical") "danger" else if (severity == "unknown") "neutral" else "warning")
            }
        }
    }
}

@Composable
private fun CategoryCell(data: RecordData, names: Map<String, String>, clear: String, tone: String, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 48.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        when (data.text("status")) {
            "clear" -> Tag(clear, "positive")
            "found" -> data.strings("categories").forEach { Tag(names[it] ?: it, tone) }
            else -> Tag("Не проверено")
        }
    }
}

@Composable
private fun Tag(text: String, tone: String = "neutral") {
    val colors = when (tone) {
        "positive" -> SuccessBackground to SuccessText
        "danger" -> ErrorBackground to ErrorText
        "warning" -> WarningBackground to WarningText
        "info" -> ActionBackground to ActionText
        "purple" -> Color(0xFFF0E8F8) to Color(0xFF63338D)
        else -> DisabledBackground to Muted
    }
    Text(text, Modifier.background(colors.first, RoundedCornerShape(6.dp)).padding(horizontal = 8.dp, vertical = 4.dp), color = colors.second, fontSize = 13.sp, lineHeight = 17.sp)
}

private fun safeOpen(value: String?, open: (String) -> Unit) {
    val uri = runCatching { java.net.URI(value.orEmpty()) }.getOrNull() ?: return
    if (uri.scheme in listOf("http", "https") && uri.host != null && uri.rawUserInfo == null) {
        runCatching { open(uri.toASCIIString()) }
    }
}
