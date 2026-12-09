package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.util.UUID

internal val nextPartNames = linkedMapOf(
    "front-bumper" to "Передний бампер", "hood" to "Капот",
    "front-left-fender" to "Переднее левое крыло", "front-right-fender" to "Переднее правое крыло",
    "rear-left-door" to "Задняя левая дверь", "front-right-door" to "Передняя правая дверь",
    "rear-right-door" to "Задняя правая дверь", "rear-left-fender" to "Заднее левое крыло",
    "rear-right-fender" to "Заднее правое крыло", "roof" to "Крыша", "trunk-lid" to "Крышка багажника",
    "rear-bumper" to "Задний бампер", "front-left-door" to "Передняя левая дверь",
)

private val automaticTitles = linkedMapOf(
    "sunroof" to "Наличие люка", "accidents_clear" to "ДТП не обнаружены",
    "legal_clear" to "Юридические риски не обнаружены", "usage_clear" to "Негативные особенности эксплуатации не выявлены",
    "body_clear" to "Кузов без замечаний", "technical_clear" to "Техническое состояние без замечаний",
)

internal fun JsonObject.text(key: String): String? = get(key)?.takeUnless { it.isJsonNull }?.asString
internal fun JsonObject.money(key: String): Long = get(key)?.takeUnless { it.isJsonNull }?.asLong ?: 0
internal fun JsonObject.flag(key: String): Boolean = get(key)?.takeUnless { it.isJsonNull }?.asBoolean == true
internal fun JsonObject.objects(key: String): List<JsonObject> = getAsJsonArray(key).map { it.asJsonObject }
internal fun jsonObject(value: Any?): JsonObject = JsonParser.parseString(NextJson.encode(value)).asJsonObject
internal fun newPosition(fields: Map<String, Any?>): JsonObject = jsonObject(fields + ("id" to UUID.randomUUID().toString()))

internal fun upgradeDemoResponse(car: JsonObject): Boolean {
    var changed = false
    for (part in car.objects("body_parts")) {
        if (!part.has("work_kind")) {
            part.addProperty("work_kind", "repair".takeIf { part.flag("repair_required") })
            changed = true
        }
    }
    for (defect in car.objects("defects")) {
        if (!defect.has("requires_remediation")) {
            defect.addProperty("requires_remediation", true)
            changed = true
        }
    }
    val summary = car.getAsJsonObject("body_summary")
    if (!summary.has("replacement_required_count")) {
        summary.addProperty("replacement_required_count", 0)
        changed = true
    }
    return changed
}

/** Debug projection keeps autonomous data independent of the network contract adapter. */
internal fun projectDemo(car: JsonObject, estimate: DemoWorkEstimate? = null) {
    upgradeDemoResponse(car)
    val listing = car.getAsJsonObject("listing")
    val characteristics = listing.getAsJsonObject("characteristics").deepCopy()
    car.objects("overrides").forEach { characteristics.add(it.text("field"), it.get("value")) }
    car.add("effective_characteristics", characteristics)
    val parts = car.objects("body_parts")
    val normal = parts.count { it.text("status") == "original" && it.text("work_kind") == null }
    val summary = mapOf(
        "all_clear" to (normal == 13), "checked_count" to parts.count { it.text("status") != "unchecked" },
        "normal_count" to normal, "painted_count" to parts.count { it.text("status") == "painted" },
        "replaced_count" to parts.count { it.text("status") == "replaced" },
        "repair_count" to parts.count { it.text("work_kind") == "repair" },
        "replacement_required_count" to parts.count { it.text("work_kind") == "replace" },
    )
    car.add("body_summary", jsonObject(summary))
    val beforeExpenses = car.objects("expenses")
    val expenses = beforeExpenses.filter { it.text("origin") == "manual" }.toMutableList()
    fun expense(origin: String, sourceId: String, title: String, comment: String?) {
        val key = if (origin == "technical_defect") "technical_defect_id" else "body_part_id"
        val saved = beforeExpenses.firstOrNull { it.text("origin") == origin && it.text(key) == sourceId }
        expenses += jsonObject(mapOf(
            "id" to (saved?.text("id") ?: UUID.randomUUID().toString()), "title" to title,
            "amount" to (estimate?.takeIf { it.sourceKey == key && it.sourceId == sourceId }?.amount ?: saved?.get("amount")),
            "included" to (saved?.flag("included") ?: true),
            "origin" to origin, "technical_defect_id" to sourceId.takeIf { key == "technical_defect_id" },
            "body_part_id" to sourceId.takeIf { key == "body_part_id" }, "source_comment" to comment,
        ))
    }
    car.objects("defects").filter { it.flag("requires_remediation") }.forEach {
        expense("technical_defect", requireNotNull(it.text("id")), requireNotNull(it.text("title")), it.text("comment"))
    }
    parts.filter { it.text("work_kind") != null }.forEach {
        val id = requireNotNull(it.text("part_id"))
        val work = if (it.text("work_kind") == "replace") "Замена" else "Ремонт"
        expense("body_repair", id, "$work: ${nextPartNames[id]}", it.text("comment"))
    }
    val beforeBenefits = car.objects("benefits")
    val benefits = beforeBenefits.filter { it.text("origin") == "manual" }.toMutableList()
    val sources = mapOf(
        "sunroof" to (characteristics.text("sunroof") == "yes"), "accidents_clear" to (car.text("accident_status") == "clear"),
        "legal_clear" to (car.getAsJsonObject("legal").text("status") == "clear"),
        "usage_clear" to (car.getAsJsonObject("usage").text("status") == "clear"), "body_clear" to (normal == 13),
        "technical_clear" to (car.text("technical_status") == "clear"),
    )
    sources.filterValues { it }.forEach { (source, _) ->
        benefits += beforeBenefits.firstOrNull { it.text("source_key") == source } ?: newPosition(mapOf(
            "title" to automaticTitles[source], "amount" to null, "included" to true, "origin" to "automatic", "source_key" to source,
        ))
    }
    fun ordered(before: List<JsonObject>, after: List<JsonObject>) = after.sortedBy { current ->
        before.indexOfFirst { it.text("id") == current.text("id") }.takeIf { it >= 0 } ?: before.size
    }
    car.add("expenses", JsonParser.parseString(NextJson.encode(ordered(beforeExpenses, expenses))))
    car.add("benefits", JsonParser.parseString(NextJson.encode(ordered(beforeBenefits, benefits))))
    val includedExpenses = expenses.filter { it.flag("included") }
    val includedBenefits = benefits.filter { it.flag("included") }
    val totalExpenses = includedExpenses.sumOf { it.money("amount") }
    val totalBenefits = includedBenefits.sumOf { it.money("amount") }
    if (expenses.sumOf { it.money("amount") } > 1_000_000_000_000L || benefits.sumOf { it.money("amount") } > 1_000_000_000_000L) {
        throw demoError("amount_out_of_range", "Превышен допустимый предел суммы.", 422)
    }
    val price = listing.money("price")
    val result = car.getAsJsonObject("negotiation")
    val negotiated = if (result != null) {
        result.get("negotiated_price")?.takeUnless { it.isJsonNull }?.asLong
    } else {
        // Bundled 1.0 fixtures and saved demo sessions stored only the discount.
        val previousDiscount = car.getAsJsonObject("economy").money("bargain")
        previousDiscount.takeIf { it in 1 until price }?.let { price - it }
    }
    car.add("negotiation", jsonObject(mapOf(
        "negotiated_price" to negotiated, "seller_discount" to negotiated?.let { price - it },
    )))
    val purchase = negotiated ?: price
    val acquisition = purchase + totalExpenses
    val target = price - totalExpenses + totalBenefits
    val unpriced = includedExpenses.count { it.get("amount").isJsonNull }
    car.add("economy", jsonObject(mapOf(
        "listing_price" to price, "purchase_price" to purchase,
        "expenses_total" to totalExpenses, "acquisition_cost" to acquisition,
        "benefits_total" to totalBenefits, "comparison_total" to acquisition - totalBenefits,
        "target_purchase_price" to target, "target_price_gap" to purchase - target, "is_provisional" to (unpriced > 0),
        "unpriced_expense_count" to unpriced,
        "included_expense_count" to includedExpenses.size, "included_benefit_count" to includedBenefits.size,
        "expense_count" to expenses.size, "benefit_count" to benefits.size,
        "green_tag_amount" to totalBenefits, "red_tag_amount" to totalExpenses,
    )))
    val hasRecords = listOf("overrides", "defects", "accidents", "notes").any { car.objects(it).isNotEmpty() } ||
        listOf("legal", "usage").any { car.getAsJsonObject(it).text("status") != "unchecked" } ||
        parts.any { it.text("status") != "unchecked" } || car.text("accident_status") != "unchecked" ||
        car.text("technical_status") != "unchecked" || expenses.isNotEmpty() || benefits.isNotEmpty() || negotiated != null
    car.addProperty("has_user_records", hasRecords)
}
