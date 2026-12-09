package ru.dedmos.dromprofit.presentation.screens.next.records

import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteCommand
import java.net.URI
import java.time.Year

internal data class RecordControl(
    val key: String, val label: String, val kind: String = "text",
    val options: Map<String, String> = emptyMap(), val limit: Int = 4000,
)
internal data class RecordFormSpec(
    val title: String,
    val defaults: Map<String, String>,
    val controls: (Map<String, String>) -> List<RecordControl>,
    val command: (Map<String, String>) -> WriteCommand,
    val hint: String? = null,
)

internal fun formSpec(car: CarDetail, section: String, item: String): RecordFormSpec? {
    fun command(method: String, suffix: String, body: Map<String, Any?>? = null) =
        WriteCommand(method, "api/cars/${car.id}/$suffix", body, car.id)
    fun comment() = RecordControl("comment", "Комментарий (необязательно)", "textarea")
    fun optional(draft: Map<String, String>, key: String) = draft[key]?.trim()?.takeIf(String::isNotEmpty)
    fun required(draft: Map<String, String>, key: String, limit: Int = 200): String {
        val value = draft[key]?.trim().orEmpty()
        require(value.isNotEmpty()) { "Заполните обязательное поле." }
        require(value.length <= limit) { "Сократите текст до $limit символов." }
        return value
    }
    fun money(draft: Map<String, String>): Long? {
        val value = draft["amount"].orEmpty().replace(Regex("[\\s\u00a0\u202f]"), "")
        if (value.isBlank()) return null
        require(value.all(Char::isDigit)) { "Укажите неотрицательную сумму в целых рублях." }
        return value.toLongOrNull()?.takeIf { it <= 1_000_000_000_000L }
            ?: throw IllegalArgumentException("Сумма превышает допустимый предел.")
    }
    fun changedWorkAmount(draft: Map<String, String>, enabled: Boolean, savedAmount: Long?): Map<String, Long?> {
        if (!enabled) return emptyMap()
        val requested = money(draft)
        val previous = if (draft.containsKey("original_amount")) draft["original_amount"]?.toLongOrNull() else savedAmount
        return if (requested == previous) emptyMap() else mapOf("estimated_work_amount" to requested)
    }
    fun workAmountDefaults(amount: Long?): Map<String, String> {
        val text = amount?.toString().orEmpty()
        return mapOf("amount" to text, "original_amount" to text)
    }
    fun decimal(value: String, max: Double, allowZero: Boolean = true): Double {
        require(Regex("\\d+(?:[.,]\\d{1,3})?").matches(value.trim())) { "Укажите число с точностью до трёх знаков." }
        return value.replace(',', '.').toDouble().also {
            require(it <= max && (allowZero || it > 0)) { "Значение за пределами допустимого диапазона." }
        }
    }
    fun values(record: RecordData?, vararg keys: String) = keys.associateWith { record?.value(it)?.toString().orEmpty() }
    if (section == "report") return RecordFormSpec("Ссылка на отчёт", mapOf("url" to car.reportUrl.orEmpty()),
        { listOf(RecordControl("url", "Ссылка на отчёт", limit = 2048)) }, { draft ->
            val url = required(draft, "url", 2048)
            val parsed = runCatching { URI(url) }.getOrNull()
            require(parsed?.scheme in listOf("http", "https") && parsed?.host != null && parsed.rawUserInfo == null && !url.contains(Regex("[\\s\\\\]"))) { "Укажите корректную HTTP(S)-ссылку." }
            command("PUT", "report", mapOf("url" to url))
        })
    if (section == "overrides" && item in characteristicNames) {
        val saved = car.overrides.find { it.text("field") == item }
        val original = car.listing.record("characteristics").value(item)
        val numeric = item in listOf("year", "mileage_km", "owner_count", "power_hp", "engine_volume_l")
        val options = when (item) { "sunroof" -> mapOf("yes" to "Есть", "no" to "Нет"); "steering_side" -> mapOf("left" to "Левый", "right" to "Правый"); else -> emptyMap() }
        return RecordFormSpec("Уточнение характеристики", mapOf("value" to (saved?.value("value") ?: original)?.toString().orEmpty(), "comment" to saved?.text("comment").orEmpty()),
            { listOf(RecordControl("value", characteristicNames.getValue(item), if (options.isNotEmpty()) "select" else if (numeric) "decimal" else "text", options, 500), comment()) },
            { draft ->
                val raw = required(draft, "value", if (item == "city") 200 else 500)
                val value: Any = when (item) {
                    "year", "mileage_km", "owner_count", "power_hp" -> {
                        val number = raw.replace(Regex("[\\s\u00a0\u202f]"), "").toLongOrNull()
                            ?: throw IllegalArgumentException("Укажите целое число.")
                        val range = when (item) { "year" -> 1000L..Year.now(java.time.ZoneOffset.UTC).value.toLong(); "owner_count" -> 1L..10000L; "power_hp" -> 1L..100000L; else -> 0L..1000000000L }
                        require(number in range) { "Значение за пределами допустимого диапазона." }
                        number
                    }
                    "engine_volume_l" -> decimal(raw, 100.0, false)
                    else -> raw
                }
                command("PUT", "overrides/$item", mapOf("value" to value, "comment" to optional(draft, "comment")))
            }, "Из объявления ${nextCharacteristic(item, original)}")
    }
    if (section == "body") {
        val saved = car.bodyParts.find { it.text("part_id") == item } ?: return null
        val savedAmount = car.expenses.find { it.text("body_part_id") == item }?.long("amount")
        return RecordFormSpec(
            bodyPartNames[item] ?: item,
            values(saved, "status", "work_kind", "paint_thickness_um", "comment") + workAmountDefaults(savedAmount),
            { draft ->
                buildList {
                    add(RecordControl("status", "Можно выбрать несколько состояний", "body-conditions"))
                    if (draft["status"] != "unchecked") {
                        add(RecordControl("paint_thickness_um", "Толщина ЛКП, мкм (необязательно)", "decimal"))
                        add(comment())
                        if (!draft["work_kind"].isNullOrEmpty()) {
                            add(RecordControl("amount", "Стоимость работ, ₽ (необязательно)", "number"))
                        }
                    }
                }
            },
            { draft ->
                val reset = draft["status"] == "unchecked"
                val work = draft["work_kind"]?.takeUnless { reset || it.isEmpty() }
                val thickness = optional(draft, "paint_thickness_um")
                command("PUT", "body/$item", mapOf(
                    "status" to draft["status"],
                    "work_kind" to work,
                    "paint_thickness_um" to if (reset || thickness == null) null else decimal(thickness, 100000.0),
                    "comment" to if (reset) null else optional(draft, "comment"),
                ) + changedWorkAmount(draft, work != null, savedAmount))
            },
        )
    }
    if (section == "legal" || section == "usage") {
        val saved = if (section == "legal") car.legal else car.usage
        val categories = if (section == "legal") legalNames else usageNames
        val selected = saved.value("categories") as? List<*> ?: emptyList<String>()
        val defaults = values(saved, "status", "comment") + categories.keys.associate { "cat_$it" to (it in selected).toString() }
        return RecordFormSpec("Результат проверки", defaults,
            { draft -> listOf(RecordControl("status", "Статус проверки", "select", statusNames(section))) +
                (if (draft["status"] == "found") categories.map { RecordControl("cat_${it.key}", it.value, "checkbox") } else emptyList()) +
                (if (draft["status"] != "unchecked") listOf(comment()) else emptyList()) },
            { draft ->
                val status = draft.getValue("status")
                val chosen = if (status == "found") categories.keys.filter { draft["cat_$it"] == "true" } else emptyList()
                require(status != "found" || chosen.isNotEmpty()) { "Выберите подходящие категории." }
                command("PUT", section, mapOf("status" to status, "categories" to chosen, "comment" to if (status == "unchecked") null else optional(draft, "comment")))
            })
    }
    if (section in listOf("technical", "accidents")) {
        val accidents = section == "accidents"
        val records = if (accidents) car.accidents else car.defects
        if (item == "status") return RecordFormSpec("Результат проверки", mapOf("status" to if (accidents) car.accidentStatus else car.technicalStatus),
            { listOf(RecordControl("status", "Статус проверки", "select", statusNames(section).filterKeys { it != "found" || records.isNotEmpty() })) },
            { command("PUT", if (accidents) "accident-status" else "technical-status", mapOf("status" to it.getValue("status"))) })
        val saved = records.find { it.text("id") == item }
        if (item != "new" && saved == null) return null
        val savedAmount = if (saved == null || accidents) null else
            car.expenses.find { it.text("technical_defect_id") == item }?.long("amount")
        return RecordFormSpec(if (accidents) "Сведения о ДТП" else "Технический недостаток",
            values(saved, "title", "date_or_period", "description", "comment") + mapOf(
                "severity" to (saved?.text("severity") ?: "unknown"),
                "requires_remediation" to (saved?.flag("requires_remediation") ?: false).toString(),
            ) + workAmountDefaults(savedAmount),
            { draft ->
                buildList {
                    if (accidents) {
                        add(RecordControl("date_or_period", "Дата или период (необязательно)", limit = 200))
                        add(RecordControl("description", "Описание повреждений (необязательно)", "textarea"))
                    } else {
                        add(RecordControl("title", "Название недостатка", limit = 200))
                        add(comment())
                    }
                    add(RecordControl("severity", "Критичность", "select", severityNames))
                    if (!accidents) {
                        add(RecordControl("requires_remediation", "Требуется устранение недостатка", "checkbox"))
                        if (draft["requires_remediation"] == "true") {
                            add(RecordControl("amount", "Предполагаемая стоимость устранения, ₽", "number"))
                        }
                    }
                }
            },
            { draft ->
                val remediation = draft["requires_remediation"] == "true"
                val body = if (accidents) mapOf("date_or_period" to optional(draft, "date_or_period"), "description" to optional(draft, "description"), "severity" to draft["severity"])
                else mapOf("title" to required(draft, "title"), "comment" to optional(draft, "comment"),
                    "severity" to draft["severity"], "requires_remediation" to remediation) +
                    changedWorkAmount(draft, remediation, savedAmount)
                val route = if (accidents) "accidents" else "defects"
                command(if (item == "new") "POST" else "PUT", route + if (item == "new") "" else "/$item", body)
            })
    }
    if (section == "notes") {
        val saved = car.notes.find { it.text("id") == item }
        if (item != "new" && saved == null) return null
        return RecordFormSpec("Текстовая заметка", values(saved, "title", "text"),
            { listOf(RecordControl("title", "Заголовок (необязательно)", limit = 200), RecordControl("text", "Текст заметки", "textarea", limit = 20000)) },
            { command(if (item == "new") "POST" else "PUT", "notes" + if (item == "new") "" else "/$item", mapOf("title" to optional(it, "title"), "text" to required(it, "text", 20000))) })
    }
    if (section == "expenses" || section == "benefits") {
        val saved = (if (section == "expenses") car.expenses else car.benefits).find { it.text("id") == item }
        if (item != "new" && saved == null) return null
        val linked = saved != null && saved.text("origin") != "manual"
        return RecordFormSpec(if (section == "expenses") "Оценка расхода" else "Оценка преимущества", values(saved, "title", "amount"),
            { (if (linked) emptyList() else listOf(RecordControl("title", "Название", limit = 200))) + RecordControl("amount", if (section == "expenses") "Предполагаемая стоимость, ₽ (необязательно)" else "Персональная ценность, ₽ (необязательно)", "number") },
            { draft ->
                val body = if (linked) mapOf("amount" to money(draft)) else mapOf("title" to required(draft, "title"), "amount" to money(draft))
                val path = section + if (item == "new") "" else "/$item" + if (linked) "/amount" else ""
                command(if (item == "new") "POST" else "PUT", path, body)
            }, saved?.text("title").takeIf { linked })
    }
    return null
}
