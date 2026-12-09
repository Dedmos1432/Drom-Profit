package ru.dedmos.dromprofit.presentation.screens.next.records

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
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
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.core.view.WindowCompat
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
    var collapsedOverview by rememberSaveable(car.id) { mutableStateOf(emptyList<String>()) }
    var editingReport by rememberSaveable(car.id) { mutableStateOf(false) }
    val section = if (location == "benefits/bargain") "bargain" else location.substringBefore('/')
    val requestedItem = location.substringAfter('/', "")
    val item = requestedItem.ifBlank {
        when (section) {
            "legal", "usage", "technical", "accidents" -> "status"
            "body" -> car.bodyParts.firstOrNull()?.text("part_id").orEmpty()
            "report" -> "edit"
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
        properties = DialogProperties(
            usePlatformDefaultWidth = false,
            dismissOnBackPress = false,
            dismissOnClickOutside = false,
            decorFitsSystemWindows = false,
        ),
    ) {
        val view = LocalView.current
        SideEffect {
            val window = (view.parent as? DialogWindowProvider)?.window
            if (window != null) WindowCompat.getInsetsController(window, view).apply {
                isAppearanceLightStatusBars = true
                isAppearanceLightNavigationBars = true
            }
        }
        BackHandler { leave(onClose) }
        Surface(color = MaterialTheme.colorScheme.surface, modifier = Modifier.fillMaxSize()) {
            Column(Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing).imePadding()) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    VehiclePhoto(
                        car.listing.text("image_url"),
                        Modifier.size(48.dp).clip(MaterialTheme.shapes.small),
                        carTitle(car),
                    )
                    Column(Modifier.weight(1f)) {
                        Text(carTitle(car), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                        Text(listOfNotNull(car.characteristics.value("year")?.toString(), car.characteristics.text("city")).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    IconButton(onClick = { leave(onClose) }, enabled = !pending) { Icon(Icons.Default.Close, "Закрыть") }
                }
                HorizontalDivider()
                if (section !in listOf("description", "report")) {
                    OutlinedButton(
                        onClick = { sectionMenu = true },
                        enabled = !pending,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)
                            .heightIn(min = 48.dp),
                    ) {
                        Text(recordSectionNames[section] ?: "Все записи", Modifier.weight(1f))
                        Icon(Icons.Default.ExpandMore, contentDescription = "Разделы записей")
                    }
                }
                val overviewScroll = rememberScrollState()
                val sectionScroll = rememberScrollState()
                LaunchedEffect(section) {
                    if (section != "all") sectionScroll.scrollTo(0)
                }
                Column(
                    Modifier.weight(1f)
                        .verticalScroll(if (section == "all") overviewScroll else sectionScroll).padding(16.dp),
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
                            SelectionContainer {
                                Text(car.listing.text("description")?.takeIf(String::isNotBlank) ?: "Описание отсутствует.")
                            }
                            SafeLink(car.listing.text("listing_url"), "Открыть объявление")
                        }
                        "report" -> {
                            RecordHeading("Отчёт об истории автомобиля")
                            val url = car.reportUrl
                            if (url == null || editingReport) {
                                RecordEditor(
                                    car, section, item, version, pending,
                                    { submit(it, onClose) },
                                    { if (url == null) onClose() else editingReport = false },
                                    { dirty = it },
                                )
                            } else {
                                Surface(
                                    shape = MaterialTheme.shapes.medium,
                                    color = MaterialTheme.colorScheme.surfaceVariant,
                                ) {
                                    Column(
                                        Modifier.fillMaxWidth().padding(16.dp),
                                        verticalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        Text("Ссылка на отчёт", fontWeight = FontWeight.SemiBold)
                                        SelectionContainer { RecordHint(url) }
                                        SafeLink(url, "Открыть отчёт")
                                        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                            TextButton(
                                                onClick = { editingReport = true },
                                                enabled = !pending,
                                            ) { Text("Редактировать ссылку") }
                                            TextButton(
                                                onClick = { submit(command("DELETE", "report")) },
                                                enabled = !pending,
                                            ) { Text("Удалить ссылку", color = MaterialTheme.colorScheme.error) }
                                        }
                                    }
                                }
                            }
                        }
                        "bargain" -> PriceAndNegotiation(car, version, pending, { submit(it) }, { dirty = it }, ::move)
                        "all" -> RecordsOverview(car, pending, collapsedOverview, { collapsedOverview = it }, ::move)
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
                            NextBodyDiagram(
                                car.bodyParts,
                                modifier = Modifier.align(Alignment.CenterHorizontally).size(width = 144.dp, height = 285.dp),
                                selected = item,
                                onSelect = if (pending) null else { part -> move("body/$part") },
                            )
                            Text("Задняя часть", modifier = Modifier.align(Alignment.CenterHorizontally), style = MaterialTheme.typography.bodySmall)
                            RecordChoice("Деталь кузова", item, bodyPartNames, !pending) { move("body/$it") }
                            RecordEditor(
                                car, section, item, version, pending,
                                { submit(it) }, { dirty = false; version++ }, { dirty = it },
                                reveal = requestedItem.isNotEmpty(),
                            )
                            SummaryPanel("Сводка по кузову", "Проверено ${car.bodySummary.long("checked_count") ?: 0} из 13 деталей",
                                "Окрашено ${car.bodySummary.long("painted_count") ?: 0} · Заменено ${car.bodySummary.long("replaced_count") ?: 0} · Требует ремонта ${car.bodySummary.long("repair_count") ?: 0} · Требует замены ${car.bodySummary.long("replacement_required_count") ?: 0}")
                        }
                        "legal", "usage" -> {
                            RecordHeading(recordSectionNames.getValue(section))
                            RecordEditor(car, section, item, version, pending, { submit(it) }, { dirty = false; version++ }, { dirty = it })
                        }
                        "accidents", "technical" -> {
                            RecordHeading(if (section == "technical") "Техническое состояние" else "ДТП")
                            val status = if (section == "technical") car.technicalStatus else car.accidentStatus
                            val records = if (section == "technical") car.defects else car.accidents
                            if (item == "status") {
                                RecordChoice("Результат проверки", status, statusNames(section), !pending) { selected ->
                                    when {
                                        selected == status -> Unit
                                        selected == "found" -> move("$section/new")
                                        else -> submit(command("PUT",
                                            if (section == "technical") "technical-status" else "accident-status",
                                            mapOf("status" to selected)))
                                    }
                                }
                            } else {
                                TextButton(onClick = { move(section) }, enabled = !pending) {
                                    Text("Результат проверки")
                                }
                                RecordEditor(car, section, item, version, pending,
                                    { submit(it) { location = section } }, { move(section) }, { dirty = it })
                            }
                            RecordList(car, section, pending, ::move, { row -> leave { submit(command("DELETE", "${if (section == "technical") "defects" else section}/${row.item}")) } })
                            if (records.isNotEmpty() && item != "new") {
                                OutlinedButton(onClick = { move("$section/new") }, enabled = !pending) {
                                    Text(if (section == "technical") "Добавить недостаток" else "Добавить ДТП")
                                }
                            }
                        }
                        "expenses", "benefits", "notes" -> {
                            RecordHeading(recordSectionNames.getValue(section))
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
                                    { submit(it) { location = section } }, { move(section) }, { dirty = it },
                                    reveal = true,
                                )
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
        if (sectionMenu) {
            RecordSectionPicker(section, onDismiss = { sectionMenu = false }) { destination ->
                sectionMenu = false
                if (destination != section) move(destination)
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
    reveal: Boolean = false,
) {
    val spec = formSpec(car, section, item) ?: return
    val saver = mapSaver<Map<String, String>>(save = { it }, restore = { saved -> saved.mapValues { it.value as String } })
    var draft by rememberSaveable(section, item, version, stateSaver = saver) { mutableStateOf(spec.defaults) }
    var baseline by rememberSaveable(section, item, version, stateSaver = saver) { mutableStateOf(spec.defaults) }
    var validation by remember(section, item, version) { mutableStateOf<String?>(null) }
    val editor = remember { BringIntoViewRequester() }
    SideEffect { onDirty(draft != baseline) }
    LaunchedEffect(section, item, reveal) {
        if (reveal) {
            withFrameNanos { }
            editor.bringIntoView()
        }
    }
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = MaterialTheme.shapes.medium,
        modifier = Modifier.bringIntoViewRequester(editor),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(spec.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            spec.hint?.let { RecordHint(it) }
            spec.controls(draft).forEach { field ->
                val value = draft[field.key].orEmpty()
                fun change(updated: String) { draft = draft + (field.key to updated); validation = null }
                when (field.kind) {
                    "body-conditions" -> {
                        Text(field.label)
                        val selected = bodyConditions(draft["status"], draft["work_kind"])
                        BodyCondition.entries.forEach { condition ->
                            Surface(
                                color = condition.color.copy(alpha = if (condition in selected) 0.58f else 0.26f),
                                shape = MaterialTheme.shapes.small,
                            ) {
                                Row(
                                    Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(
                                        value = condition in selected,
                                        enabled = !pending,
                                        role = Role.Checkbox,
                                        onValueChange = {
                                            draft = toggleBodyCondition(draft, condition)
                                            validation = null
                                        },
                                    ).padding(horizontal = 12.dp),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Checkbox(checked = condition in selected, onCheckedChange = null, enabled = !pending)
                                    Text(condition.label)
                                }
                            }
                        }
                    }
                    "select" -> RecordChoice(field.label, value, field.options, !pending, ::change)
                    "checkbox" -> Row(
                        Modifier.fillMaxWidth().heightIn(min = 48.dp).toggleable(
                            value = value == "true",
                            enabled = !pending,
                            role = Role.Checkbox,
                            onValueChange = { change(it.toString()) },
                        ),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Checkbox(checked = value == "true", onCheckedChange = null, enabled = !pending)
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
private fun RecordsOverview(
    car: CarDetail,
    pending: Boolean,
    collapsed: List<String>,
    onCollapsedChange: (List<String>) -> Unit,
    onMove: (String) -> Unit,
) {
    val sections = recordSectionNames.keys.mapNotNull { section ->
        val rows = overviewRows(car, section)
        if (rows.isEmpty()) null else section to rows
    }
    RecordHeading("Все записи")
    if (sections.isEmpty()) {
        RecordHint("Выберите раздел, чтобы добавить первую запись.")
        return
    }
    val allCollapsed = sections.all { (section, _) -> section in collapsed }
    TextButton(
        onClick = { onCollapsedChange(if (allCollapsed) emptyList() else sections.map { it.first }) },
        enabled = !pending,
    ) {
        Text(if (allCollapsed) "Развернуть всё" else "Свернуть всё")
    }
    sections.forEach { (section, rows) ->
        val closed = section in collapsed
        val amount = when (section) {
            "expenses" -> car.economy.long("expenses_total")
            "benefits" -> car.economy.long("benefits_total")
            else -> null
        }
        Surface(shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surfaceVariant) {
            Column {
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 56.dp)
                        .semantics { stateDescription = if (closed) "Свёрнуто" else "Развёрнуто" }
                        .clickable(enabled = !pending, role = Role.Button) {
                            onCollapsedChange(if (closed) collapsed - section else collapsed + section)
                        }.padding(horizontal = 14.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(recordSectionNames.getValue(section), fontWeight = FontWeight.SemiBold)
                        Text(
                            listOfNotNull(recordCount(rows.size), amount?.let(::nextMoney)).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Icon(if (closed) Icons.Default.ExpandMore else Icons.Default.ExpandLess, contentDescription = null)
                }
                if (!closed) {
                    HorizontalDivider()
                    Column(
                        Modifier.padding(horizontal = 12.dp, vertical = 4.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        rows.forEach { row -> RecordCard(row, section, pending, onMove) }
                    }
                }
            }
        }
    }
}

private fun recordCount(count: Int): String {
    val noun = when {
        count % 100 in 11..14 -> "записей"
        count % 10 == 1 -> "запись"
        count % 10 in 2..4 -> "записи"
        else -> "записей"
    }
    return "$count $noun"
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RecordSectionPicker(section: String, onDismiss: () -> Unit, onSelect: (String) -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = MaterialTheme.colorScheme.surface) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 16.dp),
        ) {
            Text(
                "Разделы записей",
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 10.dp).semantics { heading() },
                style = MaterialTheme.typography.titleLarge,
            )
            for ((key, label) in recordSectionNames) {
                val selected = key == section
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 48.dp)
                        .selectable(selected = selected, role = Role.RadioButton, onClick = { onSelect(key) })
                        .padding(horizontal = 20.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        label,
                        modifier = Modifier.weight(1f),
                        color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                    )
                    if (selected) Icon(Icons.Default.Check, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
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
private fun SafeLink(url: String?, label: String) {
    val uriHandler = LocalUriHandler.current
    val safe = runCatching { URI(url.orEmpty()) }.getOrNull()?.takeIf { it.scheme in listOf("https", "http") && it.host != null && it.userInfo == null }
    if (safe != null) TextButton(onClick = { runCatching { uriHandler.openUri(safe.toASCIIString()) } }) { Text(label) }
}
