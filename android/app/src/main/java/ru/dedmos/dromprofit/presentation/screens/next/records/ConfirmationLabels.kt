package ru.dedmos.dromprofit.presentation.screens.next.records

import ru.dedmos.dromprofit.domain.next.RecordData

internal val legalLossNames = mapOf(
    "registration_restrictions" to "Ограничения", "pledge" to "Залог", "arrest" to "Арест",
    "wanted" to "Розыск", "document_issues" to "Проблемы с документами", "other" to "Другие риски",
)
internal val usageLossNames = mapOf(
    "taxi" to "Такси", "carsharing" to "Каршеринг", "commercial" to "Коммерческая эксплуатация",
    "driving_school" to "Автошкола", "other" to "Другие особенности",
)
internal val inspectionNames = mapOf(
    "accidents" to "Проверка ДТП", "accident_status" to "Проверка ДТП",
    "defects" to "Техническое состояние", "technical" to "Техническое состояние",
    "technical_status" to "Техническое состояние", "legal" to "Юридическая информация",
    "usage" to "История эксплуатации",
    "legal.comment" to "Комментарий к проверке", "usage.comment" to "Комментарий к проверке",
)

internal fun confirmationTitle(item: RecordData): String {
    val key = item.text("key")
    return when (item.text("kind")) {
        "legal_category" -> legalLossNames[key] ?: "Юридический риск"
        "usage_category" -> usageLossNames[key] ?: "Особенность эксплуатации"
        "inspection" -> inspectionNames[key] ?: "Результат проверки"
        "body_part" -> bodyPartNames[key]?.let { "Осмотр · $it" } ?: "Осмотр детали кузова"
        "benefit" -> item.text("title")?.takeIf(String::isNotBlank) ?: "Преимущество"
        "expense" -> item.text("title")?.takeIf(String::isNotBlank) ?: "Расход"
        "accident" -> item.text("title")?.takeIf(String::isNotBlank) ?: "ДТП"
        "defect" -> item.text("title")?.takeIf(String::isNotBlank) ?: "Технический недостаток"
        "car" -> item.text("title")?.takeIf(String::isNotBlank) ?: "Автомобиль"
        else -> "Связанная запись"
    }
}
