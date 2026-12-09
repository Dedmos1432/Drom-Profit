package ru.dedmos.dromprofit.presentation.screens.next.records

import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.RecordData
import java.text.NumberFormat
import java.util.Locale

val recordSectionNames = linkedMapOf(
    "all" to "Все записи", "overrides" to "Уточнения", "bargain" to "Цена и торг", "expenses" to "Расходы",
    "benefits" to "Преимущества", "body" to "Состояние кузова", "technical" to "Тех. состояние",
    "accidents" to "ДТП", "legal" to "Юридическая информация", "usage" to "История эксплуатации",
    "notes" to "Текстовые заметки",
)

val characteristicNames = linkedMapOf(
    "year" to "Год выпуска", "city" to "Город", "mileage_km" to "Пробег",
    "owner_count" to "Количество владельцев", "body_type" to "Тип кузова", "trim" to "Комплектация",
    "sunroof" to "Люк", "steering_side" to "Расположение руля", "fuel_type" to "Тип двигателя",
    "engine_volume_l" to "Объём двигателя", "power_hp" to "Мощность двигателя",
    "transmission" to "Коробка передач", "drive_type" to "Привод",
)

val bodyPartNames = linkedMapOf(
    "front-bumper" to "Передний бампер", "hood" to "Капот",
    "front-left-fender" to "Переднее левое крыло", "front-right-fender" to "Переднее правое крыло",
    "front-left-door" to "Передняя левая дверь", "front-right-door" to "Передняя правая дверь",
    "rear-left-door" to "Задняя левая дверь", "rear-right-door" to "Задняя правая дверь",
    "roof" to "Крыша", "rear-left-fender" to "Заднее левое крыло",
    "rear-right-fender" to "Заднее правое крыло", "trunk-lid" to "Крышка багажника",
    "rear-bumper" to "Задний бампер",
)

internal val severityNames = linkedMapOf(
    "unknown" to "Не определена", "minor" to "Некритичная", "moderate" to "Средней критичности",
    "critical" to "Критичная",
)
internal val legalNames = linkedMapOf(
    "registration_restrictions" to "Ограничения на регистрационные действия",
    "pledge" to "Наличие залога", "arrest" to "Арест имущества", "wanted" to "Нахождение в розыске",
    "document_issues" to "Проблемы с документами", "other" to "Другое",
)
internal val usageNames = linkedMapOf(
    "taxi" to "Использование в такси", "carsharing" to "Использование в каршеринге",
    "commercial" to "Коммерческая эксплуатация", "driving_school" to "Эксплуатация в автошколе",
    "other" to "Другое",
)
internal fun statusNames(section: String) = linkedMapOf(
    "unchecked" to "Не проверено",
    "clear" to when (section) {
        "accidents" -> "Не обнаружено"
        "technical" -> "Без замечаний"
        "legal" -> "Риски не обнаружены"
        else -> "Особенности не выявлены"
    },
    "found" to when (section) {
        "accidents" -> "Обнаружены ДТП"
        "technical" -> "Обнаружены недостатки"
        "legal" -> "Обнаружены риски"
        else -> "Выявлены особенности"
    },
)

fun nextCharacteristic(field: String, value: Any?): String = when {
    value == null -> "Не указано"
    field == "year" -> value.toString()
    field == "sunroof" -> if (value == "yes") "Есть" else "Нет"
    field == "steering_side" -> if (value == "left") "Левый" else "Правый"
    field == "mileage_km" -> nextNumber(value) + " км"
    field == "engine_volume_l" -> nextNumber(value) + " л"
    field == "power_hp" -> nextNumber(value) + " л. с."
    else -> nextNumber(value)
}

internal fun nextNumber(value: Any?): String = if (value is Number) {
    NumberFormat.getNumberInstance(Locale.forLanguageTag("ru-RU")).apply { maximumFractionDigits = 3 }.format(value)
} else value?.toString().orEmpty()

internal fun nextMoney(value: Any?): String = if (value == null) "Не оценено" else nextNumber(value) + " ₽"
internal fun carTitle(car: CarDetail) = listOfNotNull(car.listing.text("brand"), car.listing.text("model")).joinToString(" ")

internal data class RecordRow(
    val item: String,
    val title: String,
    val detail: String? = null,
    val amount: Any? = null,
    val money: Boolean = false,
    val included: Boolean = true,
    val removable: Boolean = false,
    val source: String? = null,
)

internal fun recordRows(car: CarDetail, section: String): List<RecordRow> = when (section) {
    "overrides" -> car.overrides.map {
        val field = it.text("field").orEmpty()
        RecordRow(field, characteristicNames[field] ?: field,
            nextCharacteristic(field, car.listing.record("characteristics").value(field)) + " → " +
                nextCharacteristic(field, it.value("value")) + (it.text("comment")?.let { text -> " · $text" } ?: ""), removable = true)
    }
    "body" -> car.bodyParts.filter { it.text("status") != "unchecked" }.map {
        val part = it.text("part_id").orEmpty()
        RecordRow(part, bodyPartNames[part] ?: part, listOfNotNull(
            it.conditions().joinToString(" + ") { state -> state.label },
            it.number("paint_thickness_um")?.let { value -> "${nextNumber(value)} мкм" }, it.text("comment"),
        ).joinToString(" · "))
    }
    "expenses", "benefits" -> (if (section == "expenses") car.expenses else car.benefits).map {
        RecordRow(it.text("id").orEmpty(), it.text("title").orEmpty(), it.text("source_comment"),
            it.value("amount"), money = true, included = it.flag("included"), removable = it.text("origin") == "manual",
            source = recordSource(it))
    }
    "accidents" -> car.accidents.map {
        RecordRow(it.text("id").orEmpty(), it.text("date_or_period") ?: "ДТП",
            listOfNotNull(severityNames[it.text("severity")], it.text("description")).joinToString(" · "), removable = true)
    }
    "technical" -> car.defects.map {
        RecordRow(it.text("id").orEmpty(), it.text("title").orEmpty(),
            listOfNotNull(
                severityNames[it.text("severity")], it.text("comment"),
                if (it.flag("requires_remediation")) {
                    val amount = car.expenses.find { expense -> expense.text("technical_defect_id") == it.text("id") }?.long("amount")
                    "Требуется устранение · ${nextMoney(amount)}"
                } else null,
            ).joinToString(" · "), removable = true)
    }
    "notes" -> car.notes.map { RecordRow(it.text("id").orEmpty(), it.text("title") ?: "Заметка", it.text("text"), removable = true) }
    "legal", "usage" -> {
        val check = if (section == "legal") car.legal else car.usage
        val names = if (section == "legal") legalNames else usageNames
        if (check.text("status") == "unchecked") emptyList() else listOf(RecordRow("status",
            statusNames(section)[check.text("status")].orEmpty(),
            ((check.value("categories") as? List<*>)?.mapNotNull { names[it] }.orEmpty() + listOfNotNull(check.text("comment"))).joinToString(" · ")))
    }
    else -> emptyList()
}

internal fun recordSource(record: RecordData): String? {
    record.text("technical_defect_id")?.let { return "technical/$it" }
    record.text("body_part_id")?.let { return "body/$it" }
    return when (record.text("source_key")) {
        "sunroof" -> "overrides/sunroof"
        "accidents_clear" -> "accidents/status"
        "legal_clear" -> "legal/status"
        "usage_clear" -> "usage/status"
        "body_clear" -> "body"
        "technical_clear" -> "technical/status"
        else -> null
    }
}

internal fun overviewRows(car: CarDetail, section: String): List<RecordRow> {
    val records = recordRows(car, section)
    if (section == "bargain") {
        val price = car.negotiationPrices().agreedPrice ?: return emptyList()
        return listOf(RecordRow("edit", "Цена после переговоров", amount = price, money = true))
    }
    val status = when (section) {
        "technical" -> car.technicalStatus
        "accidents" -> car.accidentStatus
        else -> return records
    }
    return if (status == "clear") listOf(RecordRow("status", statusNames(section).getValue("clear"))) else records
}
