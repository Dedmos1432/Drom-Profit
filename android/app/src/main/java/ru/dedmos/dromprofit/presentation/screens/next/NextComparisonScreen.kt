package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material.icons.outlined.KeyboardArrowUp
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.components.VehiclePhoto
import ru.dedmos.dromprofit.presentation.screens.next.records.NextCarDialog
import ru.dedmos.dromprofit.presentation.screens.next.records.NextBodyDiagram
import ru.dedmos.dromprofit.presentation.viewmodels.NextComparisonViewModel
import java.text.NumberFormat
import java.util.Locale

private val Page = Color(0xFFF6F7F9)
private val Line = Color(0xFFDBE1E8)
private val Link = Color(0xFF1766B0)
private val BlueText = Color(0xFF124478)
private val Expanded = Color(0xFFE4F1FC)
private val Detail = Color(0xFFF0F6FC)
private val Muted = Color(0xFF526171)

@Composable
internal fun NextComparisonRoute(viewModel: NextComparisonViewModel = hiltViewModel()) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val sessionRejected by viewModel.requiresNewSession.collectAsStateWithLifecycle()
    val currentCar = state.cars.find { it.id == state.dialog?.carId }
    Scaffold(
        containerColor = Page,
        topBar = {
            Surface {
                Column(Modifier.statusBarsPadding()) {
                    Row(Modifier.fillMaxWidth().heightIn(min = 56.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(buildAnnotatedString {
                            withStyle(SpanStyle(color = Color(0xFFDB001A))) { append("Дром") }
                            append(" Профит")
                        }, style = MaterialTheme.typography.titleLarge)
                        Spacer(Modifier.weight(1f))
                        IconButton(onClick = viewModel::refresh, enabled = !state.loading && !state.pending && !state.importing) {
                            Icon(Icons.Outlined.Refresh, contentDescription = "Обновить сравнение")
                        }
                    }
                    HorizontalDivider(color = Line)
                }
            }
        },
    ) { insets ->
        Column(Modifier.fillMaxSize().padding(insets).consumeWindowInsets(insets).imePadding().padding(horizontal = 12.dp)) {
            Text("Сравнение автомобилей", Modifier.padding(top = 16.dp, bottom = 8.dp).semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
            if (viewModel.isDemo) {
                Text(
                    "Демонстрационные данные",
                    style = MaterialTheme.typography.bodySmall,
                    color = Muted,
                    modifier = Modifier.padding(bottom = 8.dp),
                )
            }
            if (state.cars.isEmpty()) Text(
                "Добавляйте автомобили по ссылке и сравнивайте их с учётом состояния и необходимых вложений",
                style = MaterialTheme.typography.bodyMedium, color = Muted, modifier = Modifier.padding(bottom = 12.dp),
            )
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.Bottom) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("Ссылка на объявление", style = MaterialTheme.typography.bodySmall)
                    OutlinedTextField(
                        value = state.url, onValueChange = viewModel::setUrl, enabled = !state.importing,
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        textStyle = MaterialTheme.typography.bodyLarge,
                        shape = RoundedCornerShape(8.dp),
                        placeholder = { Text("https://auto.drom.ru/…", style = MaterialTheme.typography.bodyMedium) },
                        isError = state.importError != null,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                        keyboardActions = KeyboardActions(onGo = { viewModel.importCar() }),
                    )
                }
                Button(
                    onClick = viewModel::importCar,
                    enabled = state.url.isNotBlank() && !state.importing && !state.loading && !state.pending && state.loadError == null,
                    shape = RoundedCornerShape(8.dp), modifier = Modifier.height(56.dp),
                    contentPadding = PaddingValues(horizontal = 14.dp),
                ) { Text(if (state.importing) "Добавляем…" else "Добавить") }
            }
            state.importError?.let { Feedback(it, true) }
            if (state.importing) Feedback("Получаем данные объявления")
            state.announcement?.let { Feedback(it) }
            Spacer(Modifier.height(12.dp))
            state.loadError?.let { message ->
                Feedback(message, true)
                TextButton(onClick = viewModel::refresh) { Text("Повторить") }
            }
            when {
                state.loading && state.cars.isEmpty() -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                state.cars.isEmpty() && state.loadError == null -> Column(
                    Modifier.fillMaxWidth().padding(top = 12.dp).border(1.dp, Line, RoundedCornerShape(8.dp)).padding(horizontal = 20.dp, vertical = 48.dp),
                    horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (state.importing) CircularProgressIndicator(Modifier.size(28.dp))
                    Text(if (state.importing) "Добавляем первый автомобиль" else "Добавьте первый автомобиль", style = MaterialTheme.typography.titleMedium)
                    Text("Вставьте ссылку на объявление Дрома, чтобы начать сравнение", color = Muted, style = MaterialTheme.typography.bodyMedium)
                }
                state.cars.isNotEmpty() -> ComparisonGrid(state.cars, state.announcement, Modifier.weight(1f).padding(bottom = 8.dp), viewModel::open)
            }
        }
    }
    val dialog = state.dialog
    if (currentCar != null && dialog != null && dialog.target != "remove") {
        NextCarDialog(currentCar, dialog.target, state.pending || state.confirmation != null, state.writeError, viewModel::write, viewModel::close)
    }
    if (currentCar != null && dialog?.target == "remove" && state.confirmation == null && state.writeError != null) {
        AlertDialog(
            onDismissRequest = viewModel::close,
            title = { Text("Не удалось удалить автомобиль") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(carName(currentCar))
                Text("Автомобиль и его записи будут удалены из сравнения.")
                state.writeError?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            } },
            confirmButton = { TextButton(enabled = !state.pending, onClick = {
                viewModel.write(WriteCommand("DELETE", "api/cars/${currentCar.id}", carId = currentCar.id), viewModel::close)
            }) { Text(if (state.pending) "Удаляем…" else "Повторить", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(enabled = !state.pending, onClick = viewModel::close) { Text("Отмена") } },
        )
    }
    state.confirmation?.let { plan ->
        AlertDialog(
            onDismissRequest = viewModel::cancelConfirmation,
            title = { Text("Подтвердите изменения") },
            text = { Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Изменение затронет связанные записи и их оценки.")
                plan.items.forEach { item ->
                    Column {
                        Text(item.text("title") ?: item.text("label") ?: lossName(item), fontWeight = FontWeight.Medium)
                        item.long("amount")?.let { Text(money(it), color = Muted) }
                        if (item["included"] == false) Text("Не учитывается", color = Muted)
                    }
                }
                if (plan.afterTotal != null && plan.afterTotal != plan.beforeTotal) Text("Итоговая стоимость изменится с ${money(plan.beforeTotal)} до ${money(plan.afterTotal)}")
                state.writeError?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            } },
            confirmButton = { Button(enabled = !state.pending, onClick = viewModel::confirm) { Text(if (state.pending) "Выполняем…" else "Подтвердить") } },
            dismissButton = { TextButton(enabled = !state.pending, onClick = viewModel::cancelConfirmation) { Text("Отмена") } },
        )
    }
    if (sessionRejected) AlertDialog(
        properties = DialogProperties(dismissOnBackPress = false, dismissOnClickOutside = false), onDismissRequest = {},
        title = { Text("Сессия больше недоступна") },
        text = { Column { Text("Сервер не принял сохранённую сессию. Новая сессия создаст отдельное сравнение."); state.writeError?.let { Text(it) } } },
        confirmButton = { Button(enabled = !state.pending && !state.loading, onClick = viewModel::restart) { Text(if (state.pending) "Создаём…" else "Начать новую сессию") } },
    )
}

@Composable
private fun Feedback(message: String, error: Boolean = false) {
    Text(message, Modifier.padding(top = 8.dp), style = MaterialTheme.typography.bodySmall, color = if (error) MaterialTheme.colorScheme.error else Muted)
}

private fun carName(car: CarDetail) = listOfNotNull(car.listing.text("brand"), car.listing.text("model")).joinToString(" ")
internal fun money(value: Long?): String = value?.let { NumberFormat.getIntegerInstance(Locale.forLanguageTag("ru-RU")).format(it) + " ₽" } ?: "Нет данных"

private fun lossName(item: RecordData) = when (item.text("kind")) {
    "expense" -> "Расход"
    "benefit" -> "Преимущество"
    "defect" -> "Технический недостаток"
    "accident" -> "Запись о ДТП"
    "body_part" -> "Результат осмотра кузова"
    "inspection" -> "Результат проверки"
    "override" -> "Уточнение характеристики"
    "note" -> "Текстовая заметка"
    else -> "Связанная запись"
}

@Composable
private fun ComparisonGrid(cars: List<CarDetail>, announcement: String?, modifier: Modifier, open: (CarDetail, String) -> Unit) {
    val horizontal = rememberScrollState()
    LaunchedEffect(cars.size, announcement) {
        if (announcement != null) {
            withFrameNanos { }
            horizontal.animateScrollTo(horizontal.maxValue)
        }
    }
    var notes by rememberSaveable { mutableStateOf(false) }
    var economy by rememberSaveable { mutableStateOf(false) }
    var features by rememberSaveable { mutableStateOf(false) }
    val uri = LocalUriHandler.current
    Column(modifier.clip(RoundedCornerShape(8.dp)).border(1.dp, Line, RoundedCornerShape(8.dp)).background(Color.White)) {
        GridLine(cars, horizontal, "", header = true) { car ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                VehiclePhoto(car.listing.text("image_url"), Modifier.weight(1f).height(76.dp).clip(RoundedCornerShape(6.dp)), carName(car))
                IconButton(onClick = { open(car, "remove") }, modifier = Modifier.size(32.dp)) { Icon(Icons.Outlined.DeleteOutline, "Удалить ${carName(car)}", Modifier.size(20.dp), tint = Muted) }
            }
            CellLink(carName(car), bold = true) { safeOpen(car.listing.text("listing_url"), uri::openUri) }
            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                CellLink(car.characteristics.long("year")?.toString() ?: "+ Год", small = true) { open(car, "overrides/year") }
                Text("·", color = Muted)
                CellLink(car.characteristics.text("city") ?: "+ Город", small = true) { open(car, "overrides/city") }
            }
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            GridLine(cars, horizontal, "Описание") { car ->
                if (car.listing.text("description_status") == "available") CellLink("Читать описание") { open(car, "description") }
                else Text(if (car.listing.text("description_status") == "absent") "Нет описания" else "Описание недоступно", color = Muted)
            }
            GridLine(cars, horizontal, "Отчёт") { car ->
                car.reportUrl?.let { url -> CellLink("Открыть отчёт ↗") { safeOpen(url, uri::openUri) } }
                CellLink(if (car.reportUrl == null) "+ Добавить ссылку" else "Изменить ссылку") { open(car, "report") }
            }
            GridLine(cars, horizontal, "Записи") { car -> OutlinedButton(onClick = { open(car, "all") }, shape = RoundedCornerShape(8.dp), contentPadding = PaddingValues(horizontal = 8.dp)) {
                Text(if (car.hasUserRecords) "Все записи" else "Добавить информацию", fontSize = 13.sp)
            } }
            GridLine(cars, horizontal, "Заметки", disclosure = notes, toggle = { notes = !notes }) { car ->
                CellLink(if (car.notes.isEmpty()) "+ Заметка" else "Текстовые (${car.notes.size})") { open(car, "notes") }
            }
            if (notes) GridLine(cars, horizontal, "Текстовые заметки", detail = true) { car ->
                if (car.notes.isEmpty()) Text("Нет заметок", color = Muted)
                car.notes.forEach { note -> Column(Modifier.clickable { open(car, "notes/${note.text("id")}") }.padding(vertical = 4.dp)) {
                    note.text("title")?.let { Text(it, fontWeight = FontWeight.Medium) }
                    Text(note.text("text").orEmpty())
                } }
            }
            GridLine(cars, horizontal, "Итоговая стоимость", disclosure = economy, toggle = { economy = !economy }) { car ->
                Text(money(car.economy.long("comparison_total")), fontSize = 18.sp, fontWeight = FontWeight.Bold)
                val added = car.economy.long("red_tag_amount") ?: 0L
                val saved = car.economy.long("green_tag_amount") ?: 0L
                if (added > 0) Tag("+${money(added)}", "danger")
                if (saved > 0) Tag("−${money(saved)}", "positive")
                val unpriced = car.economy.long("unpriced_expense_count") ?: 0L
                if (unpriced > 0) Text("Без суммы · $unpriced", style = MaterialTheme.typography.bodySmall, color = Muted)
                if ((car.economy.long("comparison_total") ?: 0L) < 0) Text("Персональная ценность преимуществ превышает затраты на приобретение", style = MaterialTheme.typography.bodySmall, color = Muted)
            }
            if (economy) {
                GridLine(cars, horizontal, "Цена объявления", detail = true) { Text(money(it.economy.long("listing_price"))) }
                GridLine(cars, horizontal, "Торг", detail = true) { car ->
                    val bargain = car.economy.long("bargain") ?: 0L
                    CellLink(if (bargain > 0) "−${money(bargain)}" else "+ Указать", color = if (bargain > 0) Color(0xFF266245) else Link) { open(car, "bargain") }
                }
                GridLine(cars, horizontal, "Цена с учётом торга", detail = true) { Text(money(it.economy.long("price_after_bargain"))) }
                GridLine(cars, horizontal, "Необходимые расходы", detail = true) { car ->
                    val amount = car.economy.long("expenses_total") ?: 0L
                    val count = car.economy.long("expense_count") ?: 0L
                    CellLink(if (amount > 0) "+${money(amount)}" else if (count > 0) money(0) else "+ Добавить", color = if (amount > 0) Color(0xFFA11D2A) else Link) { open(car, "expenses") }
                    val unpriced = car.economy.long("unpriced_expense_count") ?: 0L
                    if (unpriced > 0) Text("Без суммы · $unpriced", style = MaterialTheme.typography.bodySmall, color = Muted)
                }
                GridLine(cars, horizontal, "Затраты на приобретение", detail = true) { Text(money(it.economy.long("acquisition_cost")), fontWeight = FontWeight.Bold) }
                GridLine(cars, horizontal, "Ценность преимуществ", detail = true) { car ->
                    val amount = car.economy.long("benefits_total") ?: 0L
                    val count = car.economy.long("included_benefit_count") ?: 0L
                    if (amount > 0) Text("−${money(amount)}", color = Color(0xFF266245))
                    CellLink(if (count > 0) "Учтено · $count" else "+ Добавить") { open(car, "benefits") }
                }
                GridLine(cars, horizontal, "Рыночная оценка Дрома", detail = true) { Text(money(it.listing.long("market_valuation"))) }
            }
            CharacteristicRow(cars, horizontal, "Пробег", "mileage_km", open)
            CharacteristicRow(cars, horizontal, "Количество владельцев", "owner_count", open)
            GridLine(cars, horizontal, "ДТП") { car -> StatusCell(car.accidentStatus, car.accidents, true) { open(car, "accidents") } }
            GridLine(cars, horizontal, "Юридическая информация") { car -> CategoryCell(car.legal, legalNames, "Нет рисков", "danger") { open(car, "legal") } }
            GridLine(cars, horizontal, "История эксплуатации") { car -> CategoryCell(car.usage, usageNames, "Не выявлены", "warning") { open(car, "usage") } }
            GridLine(cars, horizontal, "Состояние кузова") { car ->
                Column(Modifier.fillMaxWidth().clickable { open(car, "body") }, verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    NextBodyDiagram(car.bodyParts, Modifier.fillMaxWidth().height(112.dp), compact = true)
                    val summary = car.bodySummary
                    val count = summary.long("checked_count") ?: 0L
                    if (count == 0L) Tag("Не проверено")
                    else {
                        for ((key, label, tone) in listOf(Triple("repair_count", "Ремонт", "danger"), Triple("painted_count", "Окрашены", "warning"), Triple("replaced_count", "Заменены", "info"))) {
                            val value = summary.long(key) ?: 0L
                            if (value > 0) Tag("$label · $value", tone)
                        }
                        if (summary.flag("all_clear")) Tag("Без замечаний", "positive")
                        else if ((summary.long("normal_count") ?: 0L) > 0 && listOf("repair_count", "painted_count", "replaced_count").all { (summary.long(it) ?: 0L) == 0L }) {
                            Tag("В норме · ${summary.long("normal_count")}", "positive")
                        }
                        Text("Проверено $count из 13", style = MaterialTheme.typography.bodySmall, color = Muted)
                    }
                }
            }
            GridLine(cars, horizontal, "Техническое состояние") { car -> StatusCell(car.technicalStatus, car.defects, false) { open(car, "technical") } }
            GridLine(cars, horizontal, "Дополнительные характеристики", disclosure = features, toggle = { features = !features }) { }
            if (features) for ((field, label) in additionalFields) CharacteristicRow(cars, horizontal, label, field, open, true)
        }
    }
}

@Composable
private fun GridLine(
    cars: List<CarDetail>, scroll: androidx.compose.foundation.ScrollState, label: String,
    header: Boolean = false, detail: Boolean = false, disclosure: Boolean? = null, toggle: (() -> Unit)? = null,
    content: @Composable ColumnScope.(CarDetail) -> Unit,
) {
    val background = when { header -> Color.White; disclosure == true -> Expanded; detail -> Detail; disclosure != null -> Page; else -> Color.White }
    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min).background(background)) {
        Column(
            Modifier.width(126.dp).fillMaxHeight().background(if (detail || disclosure == true) background else Page)
                .clickable(enabled = toggle != null, role = Role.Button) { toggle?.invoke() }
                .border(0.5.dp, Line).padding(horizontal = 10.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(label, fontSize = 13.sp, lineHeight = 18.sp, color = if (disclosure != null) BlueText else Color(0xFF20262D), fontWeight = if (disclosure != null) FontWeight.SemiBold else FontWeight.Medium)
            if (disclosure != null) Icon(if (disclosure) Icons.Outlined.KeyboardArrowUp else Icons.Outlined.KeyboardArrowDown, if (disclosure) "Свернуть $label" else "Развернуть $label", Modifier.size(18.dp), tint = Link)
        }
        Row(Modifier.weight(1f).horizontalScroll(scroll)) {
            cars.forEach { car ->
                Column(Modifier.width(216.dp).fillMaxHeight().border(0.5.dp, Line).padding(10.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    ProvideTextStyle(MaterialTheme.typography.bodyMedium) { content(car) }
                }
            }
        }
    }
}

@Composable
private fun CharacteristicRow(cars: List<CarDetail>, horizontal: androidx.compose.foundation.ScrollState, label: String, field: String, open: (CarDetail, String) -> Unit, detail: Boolean = false) {
    GridLine(cars, horizontal, label, detail = detail) { car ->
        val overridden = car.overrides.any { it.text("field") == field }
        val original = car.listing.record("characteristics")[field]
        if (overridden && original != null) Text(formatCharacteristic(field, original), color = Muted, style = MaterialTheme.typography.bodySmall, textDecoration = TextDecoration.LineThrough)
        CellLink(formatCharacteristic(field, car.characteristics[field]), color = if (overridden || car.characteristics[field] == null) BlueText else Color(0xFF20262D)) { open(car, "overrides/$field") }
    }
}

private fun formatCharacteristic(field: String, value: Any?): String = when {
    value == null -> "+ Указать"
    field == "sunroof" -> if (value == "yes") "Есть" else "Нет"
    field == "steering_side" -> if (value == "left") "Левый" else "Правый"
    value is Number -> NumberFormat.getNumberInstance(Locale.forLanguageTag("ru-RU")).format(value) + when (field) { "mileage_km" -> " км"; "engine_volume_l" -> " л"; "power_hp" -> " л. с."; else -> "" }
    else -> value.toString()
}

@Composable
private fun CellLink(text: String, bold: Boolean = false, small: Boolean = false, color: Color = Link, onClick: () -> Unit) {
    Text(text, Modifier.clickable(role = Role.Button, onClick = onClick).heightIn(min = if (small) 30.dp else 36.dp).wrapContentHeight(), color = color, style = if (small) MaterialTheme.typography.bodySmall else MaterialTheme.typography.bodyMedium, fontWeight = if (bold) FontWeight.Bold else FontWeight.Medium, fontSize = if (bold) 18.sp else if (small) 13.sp else 14.sp)
}

@Composable
private fun StatusCell(status: String, entries: List<RecordData>, accidents: Boolean, onClick: () -> Unit) {
    Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 40.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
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
    Column(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).heightIn(min = 40.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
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
        "positive" -> Color(0xFFEAFDDD) to Color(0xFF266245)
        "danger" -> Color(0xFFFFEBED) to Color(0xFFA11D2A)
        "warning" -> Color(0xFFFFF9D6) to Color(0xFF724407)
        "info" -> Expanded to BlueText
        else -> Color(0xFFEEF1F4) to Muted
    }
    Text(text, Modifier.background(colors.first, RoundedCornerShape(6.dp)).padding(horizontal = 8.dp, vertical = 4.dp), color = colors.second, fontSize = 13.sp, lineHeight = 17.sp)
}

private fun safeOpen(value: String?, open: (String) -> Unit) {
    val uri = runCatching { java.net.URI(value.orEmpty()) }.getOrNull() ?: return
    if (uri.scheme in listOf("http", "https") && uri.host != null && uri.rawUserInfo == null) runCatching { open(uri.toASCIIString()) }
}

private val additionalFields = linkedMapOf("body_type" to "Тип кузова", "trim" to "Комплектация", "sunroof" to "Люк", "steering_side" to "Расположение руля", "fuel_type" to "Тип двигателя", "engine_volume_l" to "Объём двигателя", "power_hp" to "Мощность двигателя", "transmission" to "Коробка передач", "drive_type" to "Привод")
private val legalNames = mapOf("registration_restrictions" to "Ограничения", "pledge" to "Залог", "arrest" to "Арест", "wanted" to "Розыск", "document_issues" to "Проблемы с документами", "other" to "Другие риски")
private val usageNames = mapOf("taxi" to "Такси", "carsharing" to "Каршеринг", "commercial" to "Коммерческая эксплуатация", "driving_school" to "Автошкола", "other" to "Другие особенности")
