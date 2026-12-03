package ru.dedmos.dromprofit.presentation.screens.next.records

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.mapSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.components.VehiclePhoto
import java.net.URI

@Composable
fun NextCarDialog(
    car: CarDetail,
    target: String,
    pending: Boolean,
    error: String?,
    onCommand: (WriteCommand, () -> Unit) -> Unit,
    onClose: () -> Unit,
) {
    var location by rememberSaveable(car.id, target) { mutableStateOf(target) }
    var version by rememberSaveable(car.id) { mutableStateOf(0) }
    var dirty by remember { mutableStateOf(false) }
    var leaving by remember { mutableStateOf<(() -> Unit)?>(null) }
    var sectionMenu by remember { mutableStateOf(false) }
    val section = location.substringBefore('/')
    val requestedItem = location.substringAfter('/', "")
    val item = requestedItem.ifBlank {
        when (section) {
            "legal", "usage", "technical", "accidents" -> "status"
            "body" -> car.bodyParts.firstOrNull()?.text("part_id").orEmpty()
            "bargain", "report" -> "edit"
            else -> ""
        }
    }
    fun leave(action: () -> Unit) {
        if (!pending) if (dirty) leaving = action else action()
    }
    fun move(destination: String) = leave {
        dirty = false
        location = destination
        version++
    }
    fun submit(command: WriteCommand, after: () -> Unit = {}) {
        if (!pending) onCommand(command) {
            dirty = false
            version++
            after()
        }
    }
    fun command(method: String, suffix: String, body: Map<String, Any?>? = null) =
        WriteCommand(method, "api/cars/${car.id}/$suffix", body, car.id)

    Dialog(
        onDismissRequest = { leave(onClose) },
        properties = DialogProperties(usePlatformDefaultWidth = false, dismissOnBackPress = false, dismissOnClickOutside = false),
    ) {
        BackHandler { leave(onClose) }
        Surface(color = Color.White, modifier = Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).imePadding()) {
                Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    VehiclePhoto(car.listing.text("image_url"), Modifier.size(56.dp), carTitle(car))
                    Column(Modifier.weight(1f)) {
                        Text(carTitle(car), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        Text(listOfNotNull(car.characteristics.value("year")?.toString(), car.characteristics.text("city")).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    IconButton(onClick = { leave(onClose) }, enabled = !pending) { Icon(Icons.Default.Close, "Закрыть") }
                }
                HorizontalDivider()
                if (section !in listOf("description", "report", "bargain")) {
                    Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)) {
                        OutlinedButton(onClick = { sectionMenu = true }, enabled = !pending, modifier = Modifier.fillMaxWidth()) {
                            Text(recordSectionNames[section] ?: "Все записи", Modifier.weight(1f))
                            Icon(Icons.Default.ExpandMore, null)
                        }
                        DropdownMenu(expanded = sectionMenu, onDismissRequest = { sectionMenu = false }) {
                            recordSectionNames.forEach { (key, label) ->
                                DropdownMenuItem(text = { Text(label) }, onClick = { sectionMenu = false; move(key) })
                            }
                        }
                    }
                }
                val scroll = rememberScrollState()
                LaunchedEffect(section) { scroll.scrollTo(0) }
                Column(
                    Modifier.weight(1f).verticalScroll(scroll).padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                ) {
                    if (pending) Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                        Text("Сохраняем изменения…")
                    }
                    error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    when (section) {
                        "description" -> {
                            RecordHeading("Описание объявления")
                            RecordHint("Оригинальный текст продавца")
                            Text(car.listing.text("description")?.takeIf(String::isNotBlank) ?: "Описание отсутствует.")
                            SafeLink(car.listing.text("listing_url"), "Открыть объявление")
                        }
                        "report" -> {
                            RecordHeading("Отчёт об автомобиле")
                            car.reportUrl?.let { url ->
                                Text(url)
                                SafeLink(url, "Открыть отчёт")
                                TextButton(onClick = { leave { submit(command("DELETE", "report")) } }, enabled = !pending) { Text("Удалить ссылку") }
                            }
                            RecordEditor(car, section, item, version, pending, { submit(it) }, { leave(onClose) }, { dirty = it })
                        }
                        "bargain" -> RecordEditor(car, section, item, version, pending, { submit(it) }, { leave(onClose) }, { dirty = it })
                        "all" -> RecordsOverview(car, pending, ::move)
                        "overrides" -> {
                            RecordHeading("Уточнение характеристик")
                            RecordChoice("Характеристика", requestedItem, characteristicNames, !pending) { move("overrides/$it") }
                            if (item.isNotEmpty()) RecordEditor(car, section, item, version, pending, { submit(it) { location = section } }, { move(section) }, { dirty = it })
                            RecordList(car, section, pending, ::move, { row -> leave { submit(command("DELETE", "overrides/${row.item}")) } })
                        }
                        "body" -> {
                            RecordHeading("Состояние кузова")
                            RecordHint("Отметьте состояние отдельных деталей автомобиля")
                            Text("Передняя часть", modifier = Modifier.align(Alignment.CenterHorizontally), style = MaterialTheme.typography.bodySmall)
                            NextBodyDiagram(car.bodyParts, modifier = Modifier.align(Alignment.CenterHorizontally), selected = item, onSelect = { move("body/$it") })
                            Text("Задняя часть", modifier = Modifier.align(Alignment.CenterHorizontally), style = MaterialTheme.typography.bodySmall)
                            BodyLegend()
                            RecordChoice("Деталь кузова", item, bodyPartNames, !pending) { move("body/$it") }
                            RecordEditor(car, section, item, version, pending, { submit(it) }, { dirty = false; version++ }, { dirty = it })
                            SummaryPanel("Сводка по кузову", "Проверено ${car.bodySummary.long("checked_count") ?: 0} из 13 деталей",
                                "Окрашено ${car.bodySummary.long("painted_count") ?: 0} · Заменено ${car.bodySummary.long("replaced_count") ?: 0} · Требует ремонта ${car.bodySummary.long("repair_count") ?: 0}")
                        }
                        "legal", "usage" -> {
                            RecordHeading(recordSectionNames.getValue(section))
                            RecordEditor(car, section, item, version, pending, { submit(it) }, { dirty = false; version++ }, { dirty = it })
                        }
                        "accidents", "technical" -> {
                            RecordHeading(if (section == "technical") "Техническое состояние" else "ДТП")
                            RecordEditor(car, section, "status", version, pending, { submit(it) }, { dirty = false; version++ }, { if (item == "status") dirty = it })
                            if (item != "status" && item.isNotEmpty()) RecordEditor(car, section, item, version, pending,
                                { submit(it) { location = section } }, { move(section) }, { dirty = it })
                            RecordList(car, section, pending, ::move, { row -> leave { submit(command("DELETE", "${if (section == "technical") "defects" else section}/${row.item}")) } })
                            OutlinedButton(onClick = { move("$section/new") }, enabled = !pending) { Text(if (section == "technical") "Добавить недостаток" else "Добавить ДТП") }
                        }
                        "expenses", "benefits", "notes" -> {
                            RecordHeading(recordSectionNames.getValue(section))
                            if (section == "benefits") {
                                TextButton(onClick = { move("benefits/bargain") }, enabled = !pending) { Text("Торг с продавцом · ${nextMoney(car.economy.value("bargain"))}") }
                            }
                            if (section != "notes") {
                                val expense = section == "expenses"
                                SummaryPanel(if (expense) "Учтённые расходы" else "Общая оценённая ценность преимуществ",
                                    nextMoney(car.economy.value(if (expense) "expenses_total" else "benefits_total")),
                                    if (expense) "${car.economy.long("unpriced_expense_count") ?: 0} без стоимости" else null)
                            }
                            if (item.isNotEmpty()) {
                                recordRows(car, section).find { it.item == item }?.source?.let { source ->
                                    TextButton(onClick = { move(source) }, enabled = !pending) { Text("Источник · ${recordSectionNames[source.substringBefore('/')]}") }
                                }
                                RecordEditor(car, section, item, version, pending,
                                    { submit(it) { location = section } }, { move(section) }, { dirty = it })
                            }
                            RecordList(car, section, pending, ::move,
                                { row -> leave { submit(command("DELETE", "$section/${row.item}")) } },
                                { row -> leave { submit(command("PUT", "$section/${row.item}/inclusion", mapOf("included" to !row.included))) } })
                            OutlinedButton(onClick = { move("$section/new") }, enabled = !pending) {
                                Text(when (section) { "expenses" -> "Добавить расход"; "benefits" -> "Добавить преимущество"; else -> "Добавить заметку" })
                            }
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                }
            }
        }
    }
    leaving?.let { action ->
        AlertDialog(
            onDismissRequest = { leaving = null },
            title = { Text("Есть несохранённые изменения") },
            text = { Text("Если вы продолжите, внесённые изменения не будут сохранены.") },
            confirmButton = { TextButton(onClick = { leaving = null; dirty = false; action() }) { Text("Не сохранять") } },
            dismissButton = { TextButton(onClick = { leaving = null }) { Text("Продолжить редактирование") } },
        )
    }
}

@Composable
private fun RecordEditor(
    car: CarDetail,
    section: String,
    item: String,
    version: Int,
    pending: Boolean,
    onSave: (WriteCommand) -> Unit,
    onCancel: () -> Unit,
    onDirty: (Boolean) -> Unit,
) {
    val spec = formSpec(car, section, item) ?: return
    val saver = mapSaver<Map<String, String>>(save = { it }, restore = { saved -> saved.mapValues { it.value as String } })
    var draft by rememberSaveable(section, item, version, stateSaver = saver) { mutableStateOf(spec.defaults) }
    var baseline by rememberSaveable(section, item, version, stateSaver = saver) { mutableStateOf(spec.defaults) }
    var validation by remember(section, item, version) { mutableStateOf<String?>(null) }
    SideEffect { onDirty(draft != baseline) }
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = MaterialTheme.shapes.medium) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(spec.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            spec.hint?.let { RecordHint(it) }
            spec.controls(draft).forEach { field ->
                val value = draft[field.key].orEmpty()
                fun change(updated: String) { draft = draft + (field.key to updated); validation = null }
                when (field.kind) {
                    "select" -> RecordChoice(field.label, value, field.options, !pending, ::change)
                    "checkbox" -> Row(
                        Modifier.fillMaxWidth().clickable(enabled = !pending) { change((value != "true").toString()) },
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = value == "true", onCheckedChange = { change(it.toString()) }, enabled = !pending)
                        Text(field.label)
                    }
                    else -> OutlinedTextField(
                        value = value,
                        onValueChange = { if (it.length <= field.limit) change(it) },
                        label = { Text(field.label) },
                        enabled = !pending,
                        singleLine = field.kind != "textarea",
                        minLines = if (field.kind == "textarea") 3 else 1,
                        modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = KeyboardOptions(keyboardType = when (field.kind) { "number" -> KeyboardType.Number; "decimal" -> KeyboardType.Decimal; else -> KeyboardType.Text }),
                    )
                }
            }
            if (section == "bargain" || section == "benefits" && item == "bargain") {
                val amount = draft["amount"]?.replace(" ", "")?.toLongOrNull()
                val price = car.economy.long("listing_price")
                if (price != null && (amount == null || amount in 0 until price)) Text("Цена с учётом торга ${nextMoney(price - (amount ?: 0))}")
            }
            validation?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { draft = baseline; onDirty(false); onCancel() }, enabled = !pending, modifier = Modifier.weight(1f)) { Text("Отмена") }
                Button(
                    onClick = {
                        val result = runCatching { spec.command(draft) }
                        result.onSuccess(onSave).onFailure { validation = it.message ?: "Проверьте заполненные поля." }
                    },
                    enabled = !pending && draft != baseline,
                    modifier = Modifier.weight(1f),
                ) { Text("Сохранить") }
            }
        }
    }
}

@Composable
private fun RecordList(
    car: CarDetail,
    section: String,
    pending: Boolean,
    onMove: (String) -> Unit,
    onDelete: (RecordRow) -> Unit,
    onToggle: ((RecordRow) -> Unit)? = null,
) {
    val rows = recordRows(car, section)
    if (rows.isEmpty()) RecordHint("Записей пока нет.")
    var previousSource: Boolean? = null
    val sorted = if (section in listOf("expenses", "benefits")) rows.sortedBy { it.source == null } else rows
    sorted.forEach { row ->
        if (section in listOf("expenses", "benefits") && previousSource != (row.source != null)) {
            Text(if (row.source != null) {
                if (section == "expenses") "Расходы по результатам осмотра" else "Преимущества по результатам проверки"
            } else if (section == "expenses") "Дополнительные расходы" else "Дополнительные преимущества", fontWeight = FontWeight.SemiBold)
            previousSource = row.source != null
        }
        RecordCard(row, section, pending, onMove)
        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            if (row.source != null && onToggle != null) TextButton(onClick = { onToggle(row) }, enabled = !pending) { Text(if (row.included) "Не учитывать" else "Учитывать") }
            if (row.removable) TextButton(onClick = { onDelete(row) }, enabled = !pending) { Text(if (section == "overrides") "Сбросить уточнение" else "Удалить") }
        }
        HorizontalDivider()
    }
}

@Composable
private fun RecordCard(row: RecordRow, section: String, pending: Boolean, onMove: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
        TextButton(onClick = { onMove("$section/${row.item}") }, enabled = !pending) {
            Text(row.title, fontWeight = FontWeight.SemiBold, modifier = Modifier.fillMaxWidth())
        }
        row.detail?.takeIf(String::isNotBlank)?.let { Text(it) }
        if (row.money) Text(nextMoney(row.amount), color = if (!row.included) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary)
        if (!row.included) RecordHint("Не учитывается")
        row.source?.let { source -> TextButton(onClick = { onMove(source) }, enabled = !pending) { Text("Источник · ${recordSectionNames[source.substringBefore('/')]}") } }
    }
}

@Composable
private fun RecordsOverview(car: CarDetail, pending: Boolean, onMove: (String) -> Unit) {
    var collapsed by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val sections = recordSectionNames.keys.filter { it != "all" && overviewRows(car, it).isNotEmpty() }
    RecordHeading("Все записи")
    RecordHint("Вся сохранённая информация об автомобиле")
    if (sections.isEmpty()) {
        RecordHint("Выберите нужный раздел, чтобы уточнить характеристики, внести результаты проверки или рассчитать расходы.")
    } else {
        TextButton(onClick = { collapsed = if (sections.all { it in collapsed }) emptyList() else sections }, enabled = !pending) {
            Text(if (sections.all { it in collapsed }) "Развернуть всё" else "Свернуть всё")
        }
        sections.forEach { section ->
            Surface(shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surfaceVariant) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(Modifier.fillMaxWidth().clickable { collapsed = if (section in collapsed) collapsed - section else collapsed + section }, verticalAlignment = Alignment.CenterVertically) {
                        Text(recordSectionNames.getValue(section), Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
                        Text(overviewRows(car, section).size.toString())
                        Icon(Icons.Default.ExpandMore, if (section in collapsed) "Развернуть раздел" else "Свернуть раздел")
                    }
                    if (section !in collapsed) overviewRows(car, section).forEach { row -> RecordCard(row, section, pending, onMove) }
                }
            }
        }
    }
}

@Composable
internal fun RecordChoice(label: String, value: String, options: Map<String, String>, enabled: Boolean, onChange: (String) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, style = MaterialTheme.typography.labelLarge)
        Box {
            OutlinedButton(onClick = { expanded = true }, enabled = enabled, modifier = Modifier.fillMaxWidth()) {
                Text(options[value] ?: "Выберите значение", Modifier.weight(1f))
                Icon(Icons.Default.ExpandMore, null)
            }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                options.forEach { (key, text) -> DropdownMenuItem(text = { Text(text) }, onClick = { expanded = false; onChange(key) }) }
            }
        }
    }
}

@Composable
private fun RecordHeading(text: String) = Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, modifier = Modifier.semantics { heading() })

@Composable
private fun RecordHint(text: String) = Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)

@Composable
private fun SummaryPanel(title: String, value: String, detail: String?) {
    Column(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceVariant, MaterialTheme.shapes.medium).padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title)
        Text(value, fontWeight = FontWeight.Bold)
        detail?.let { RecordHint(it) }
    }
}

@Composable
private fun BodyLegend() {
    val colors = listOf(Color(0xFFE2E6EB), Color(0xFF9CDA82), Color(0xFFFFD35C), Color(0xFF83B9F5), Color(0xFFF58B91))
    val labels = bodyStatusNames.values.toList() + "Требуется ремонт"
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        labels.forEachIndexed { index, label ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(12.dp).background(colors[index], MaterialTheme.shapes.small))
                Text(label, style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
private fun SafeLink(url: String?, label: String) {
    val uriHandler = LocalUriHandler.current
    val safe = runCatching { URI(url.orEmpty()) }.getOrNull()?.takeIf { it.scheme in listOf("https", "http") && it.host != null && it.userInfo == null }
    if (safe != null) TextButton(onClick = { runCatching { uriHandler.openUri(safe.toASCIIString()) } }) { Text(label) }
}
