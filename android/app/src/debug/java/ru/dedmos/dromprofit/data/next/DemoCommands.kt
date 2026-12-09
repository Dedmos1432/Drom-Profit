package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.WriteCommand

internal fun demoError(code: String, message: String, status: Int = 409) =
    ComparisonApiException(code, message, status)

internal data class DemoWorkEstimate(val sourceKey: String, val sourceId: String, val amount: JsonElement)

internal fun changeDemo(car: JsonObject, command: WriteCommand): DemoWorkEstimate? {
    val path = command.path.trim('/').split('/').drop(3)
    val section = path.getOrNull(0) ?: throw demoError("not_found", "Запись не найдена.", 404)
    val item = path.getOrNull(1)
    val action = path.getOrNull(2)
    val method = command.method.uppercase()
    val body = jsonObject(command.body ?: emptyMap<String, Any?>())
    fun validateAmount(key: String) {
        val value = body.get(key)?.takeUnless { it.isJsonNull } ?: return
        val amount = value.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asString?.toLongOrNull()
        if (amount == null || amount !in 0L..1_000_000_000_000L) {
            throw demoError("amount_out_of_range", "Введите целую сумму от 0 до 1 000 000 000 000 рублей.", 422)
        }
    }
    validateAmount("amount")
    validateAmount("estimated_work_amount")
    val amount = body.remove("estimated_work_amount")
    var estimate: DemoWorkEstimate? = null
    fun workEstimate(key: String, id: String, enabled: Boolean) {
        if (!enabled && amount != null && !amount.isJsonNull) {
            throw demoError("incompatible_state", "Стоимость можно указать только для назначенных работ.", 422)
        }
        if (enabled && amount != null) estimate = DemoWorkEstimate(key, id, amount)
    }
    when (section) {
        "overrides" -> {
            val entries = car.objects("overrides").filterNot { it.text("field") == item }.toMutableList()
            if (method != "DELETE") {
                require(!body.get("value").isJsonNull)
                body.addProperty("field", item)
                if (!body.has("comment")) body.add("comment", null)
                entries += body
            }
            car.add("overrides", JsonParser.parseString(NextJson.encode(entries)))
        }
        "report" -> car.add("report_url", if (method == "DELETE") null else body.get("url"))
        "negotiation" -> {
            val price = when (method) {
                "DELETE" -> null
                "PUT" -> {
                    val asking = car.getAsJsonObject("listing").money("price")
                    body.get("negotiated_price")
                        ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }
                        ?.asString?.toLongOrNull()?.takeIf { it in 1..asking }
                        ?: throw demoError("validation_error", "Введите целую цену не выше цены объявления.", 422)
                }
                else -> throw demoError("not_found", "Запись не найдена.", 404)
            }
            car.add("negotiation", jsonObject(mapOf("negotiated_price" to price)))
        }
        "legal", "usage" -> {
            val status = body.text("status")
            if (status !in listOf("unchecked", "clear", "found") ||
                (status == "found") != (body.getAsJsonArray("categories").size() > 0)) {
                throw demoError("validation_error", "Выберите категории для обнаруженных сведений.", 422)
            }
            if (!body.has("comment") || status == "unchecked") body.add("comment", null)
            car.add(section, body)
        }
        "accident-status", "technical-status" -> {
            val collection = if (section == "accident-status") "accidents" else "defects"
            val status = body.text("status")
            if (status !in listOf("unchecked", "clear", "found") || (status == "found" && car.objects(collection).isEmpty())) {
                throw demoError("validation_error", "Сначала добавьте запись.", 422)
            }
            if (status != "found") car.add(collection, JsonParser.parseString("[]"))
            car.addProperty(if (section == "accident-status") "accident_status" else "technical_status", status)
        }
        "body" -> {
            val part = car.objects("body_parts").firstOrNull { it.text("part_id") == item }
                ?: throw demoError("not_found", "Деталь не найдена.", 404)
            val status = body.text("status")
            if (status !in listOf("unchecked", "original", "painted", "replaced")) {
                throw demoError("validation_error", "Выберите состояние детали.", 422)
            }
            val workKind = when {
                body.has("work_kind") -> body.text("work_kind")
                body.flag("repair_required") -> part.text("work_kind") ?: "repair"
                body.has("repair_required") && (part.text("work_kind") != "replace" || status == "unchecked") -> null
                else -> throw demoError("incompatible_state", "Укажите вид работ явно.", 422)
            }
            val inconsistent = body.has("repair_required") && body.flag("repair_required") != (workKind != null)
            if (workKind !in listOf(null, "repair", "replace") || inconsistent ||
                status == "unchecked" && (workKind != null || body.text("comment") != null ||
                    body.get("paint_thickness_um")?.isJsonNull == false)
            ) {
                throw demoError("incompatible_state", "Сочетание состояния и работ недопустимо.", 422)
            }
            workEstimate("body_part_id", requireNotNull(item), workKind != null)
            part.addProperty("status", status)
            part.addProperty("work_kind", workKind)
            part.addProperty("repair_required", workKind != null)
            part.add("paint_thickness_um", body.get("paint_thickness_um"))
            part.add("comment", body.get("comment"))
        }
        "accidents", "defects", "notes", "expenses", "benefits" -> {
            val entries = car.objects(section).toMutableList()
            if (method == "POST") {
                val fields = NextJson.objectValue(NextJson.parse(body.toString())).toMutableMap()
                if (section == "expenses" || section == "benefits") {
                    if (body.text("title").isNullOrBlank()) throw demoError("validation_error", "Введите название.", 422)
                    fields.putAll(mapOf("origin" to "manual", "included" to true))
                    if (section == "expenses") fields.putAll(mapOf("body_part_id" to null, "technical_defect_id" to null, "source_comment" to null))
                    else fields["source_key"] = null
                }
                if (section == "notes" && body.text("text").isNullOrBlank()) throw demoError("validation_error", "Введите текст заметки.", 422)
                if (section == "defects") {
                    if (body.text("title").isNullOrBlank()) throw demoError("validation_error", "Введите название.", 422)
                    if (!fields.containsKey("comment")) fields["comment"] = null
                    fields.putIfAbsent("requires_remediation", true)
                }
                val created = newPosition(fields)
                entries += created
                if (section == "defects") workEstimate("technical_defect_id", requireNotNull(created.text("id")), created.flag("requires_remediation"))
            } else {
                val index = entries.indexOfFirst { it.text("id") == item }
                if (index < 0) throw demoError("not_found", "Запись не найдена.", 404)
                val existing = entries[index]
                if (section in listOf("expenses", "benefits")) {
                    val manual = existing.text("origin") == "manual"
                    if ((action != null) == manual) throw demoError("validation_error", "Измените связанную запись через её источник.", 422)
                }
                if (method == "DELETE") {
                    entries.removeAt(index)
                } else {
                    if (section == "defects") {
                        if (body.text("title").isNullOrBlank()) throw demoError("validation_error", "Введите название.", 422)
                        val remediation = if (body.has("requires_remediation")) body.flag("requires_remediation")
                            else existing.flag("requires_remediation")
                        workEstimate("technical_defect_id", requireNotNull(item), remediation)
                    }
                    body.entrySet().forEach { existing.add(it.key, it.value) }
                }
            }
            car.add(section, JsonParser.parseString(NextJson.encode(entries)))
            if (section == "accidents" || section == "defects") {
                car.addProperty(if (section == "accidents") "accident_status" else "technical_status", if (entries.isEmpty()) "unchecked" else "found")
            }
        }
        else -> throw demoError("not_found", "Операция не найдена.", 404)
    }
    return estimate
}

internal fun demoLosses(before: JsonObject, after: JsonObject?, path: String): List<Map<String, Any?>> {
    val items = mutableListOf<Map<String, Any?>>()
    fun add(kind: String, key: String, title: String, amount: Long? = null, included: Boolean? = null) {
        items += mapOf("kind" to kind, "key" to key, "title" to title, "amount" to amount, "included" to included)
    }
    if (after == null) {
        val listing = before.getAsJsonObject("listing")
        add("car", requireNotNull(before.text("id")), "${listing.text("brand")} ${listing.text("model")}")
        return items
    }
    val statusChanged = path.endsWith("-status")
    if (statusChanged) {
        for ((collection, kind, title) in listOf(Triple("accidents", "accident", "ДТП"), Triple("defects", "defect", "Недостаток"))) {
            before.objects(collection).filter { previous -> after.objects(collection).none { it.text("id") == previous.text("id") } }.forEach {
                add(kind, requireNotNull(it.text("id")), it.text("title") ?: it.text("date_or_period") ?: title)
            }
        }
        for ((field, source, label) in listOf(
            Triple("accident_status", "accidents_clear", "Результат проверки ДТП"),
            Triple("technical_status", "technical_clear", "Результат технической проверки"),
        )) {
            val valued = before.objects("benefits").any {
                it.text("source_key") == source && it.flag("included") && it.money("amount") > 0L
            }
            if (valued && before.text(field) == "clear" && after.text(field) == "unchecked") {
                add("inspection", field, label)
            }
        }
    }
    for (section in listOf("legal", "usage")) {
        val previous = before.getAsJsonObject(section)
        val current = after.getAsJsonObject(section)
        if (previous.text("status") == current.text("status")) continue
        previous.getAsJsonArray("categories").forEach { add(if (section == "legal") "legal_category" else "usage_category", it.asString, demoCategoryLabel(it.asString)) }
        if (current.text("status") == "unchecked" && previous.text("status") != "unchecked") {
            add("inspection", section, if (section == "legal") "Юридическая проверка" else "История эксплуатации")
        }
    }
    for (section in listOf("expenses", "benefits")) {
        val removed = before.objects(section).filter { previous ->
            previous.text("origin") != "manual" && after.objects(section).none { it.text("id") == previous.text("id") } &&
                if (section == "expenses") (!previous.get("amount").isJsonNull || statusChanged)
                else previous.flag("included") && previous.money("amount") > 0
        }
        removed.forEach { add(if (section == "expenses") "expense" else "benefit", requireNotNull(it.text("id")), requireNotNull(it.text("title")), it.get("amount").takeUnless { amount -> amount.isJsonNull }?.asLong, it.flag("included")) }
    }
    return items
}

private fun demoCategoryLabel(key: String) = mapOf(
    "registration_restrictions" to "Ограничения на регистрационные действия", "pledge" to "Наличие залога",
    "arrest" to "Арест имущества", "wanted" to "Розыск", "document_issues" to "Проблемы с документами",
    "taxi" to "Такси", "carsharing" to "Каршеринг", "commercial" to "Коммерческая эксплуатация",
    "driving_school" to "Автошкола", "other" to "Другое",
)[key] ?: key
