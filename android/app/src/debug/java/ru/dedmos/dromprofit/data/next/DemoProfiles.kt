package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonObject
import com.google.gson.JsonParser

private data class DemoProfile(
    val photo: String,
    val characteristics: Map<String, Any?>,
    val description: String? = null,
    val report: String? = null,
    val note: Pair<String, String>? = null,
)

private val profiles = mapOf(
    "990000001" to DemoProfile("camry-xv50-silver.jpg", mapOf(
        "body_type" to "Седан", "trim" to "Элеганс", "steering_side" to "left", "fuel_type" to "Бензин",
        "engine_volume_l" to 2.5, "power_hp" to 180, "transmission" to "Автомат", "drive_type" to "Передний",
    ), "Toyota Camry 2018 года. По объявлению пробег 125 000 км. Предлагаю посмотреть автомобиль во Владивостоке по предварительной договорённости.\n\nИсторию обслуживания и документы покажу на осмотре. Проверку можно провести в выбранном вами сервисе.", "toyota-camry"),
    "990000002" to DemoProfile("mazda6-gj.jpg", mapOf(
        "year" to 2017, "city" to "Красноярск", "mileage_km" to 112000, "owner_count" to 2,
        "body_type" to "Седан", "trim" to "Active", "steering_side" to "left", "fuel_type" to "Бензин",
        "engine_volume_l" to 2, "power_hp" to 150, "transmission" to "Автомат", "drive_type" to "Передний",
    ), "Mazda 6, два владельца. Осмотр в Красноярске по договорённости.\n\nСервисные документы покажу при встрече.",
        note = "Перед осмотром" to "Уточнить, какие работы выполнялись на последнем ТО."),
    "990000003" to DemoProfile("kia-optima-jf-2018.jpg", mapOf(
        "city" to "Хабаровск", "mileage_km" to 121500, "body_type" to "Седан", "trim" to "Luxe",
        "steering_side" to "left", "fuel_type" to "Бензин", "engine_volume_l" to 2,
        "power_hp" to 150, "transmission" to "Автомат", "drive_type" to "Передний",
    )),
    "990000004" to DemoProfile("accord-ix.jpg", mapOf(
        "year" to 2016, "city" to "Хабаровск", "mileage_km" to 130000, "owner_count" to 3,
        "body_type" to "Седан", "trim" to "Sport", "steering_side" to "left", "fuel_type" to "Бензин",
        "engine_volume_l" to 2.4, "power_hp" to 180, "transmission" to "Вариатор", "drive_type" to "Передний",
    ), report = "honda-accord"),
    "990000005" to DemoProfile("rav4-xa40.jpg", mapOf(
        "year" to 2016, "city" to "Новосибирск", "mileage_km" to 98000, "owner_count" to 2,
        "body_type" to "Кроссовер", "trim" to "Комфорт", "steering_side" to "left", "fuel_type" to "Бензин",
        "engine_volume_l" to 2, "power_hp" to 146, "transmission" to "Вариатор", "drive_type" to "Полный",
    ), "Toyota RAV4 с полным приводом. Осмотр в Новосибирске.\n\nНа встрече можно сверить документы и комплектацию."),
    "990000006" to DemoProfile("x-trail-t32.jpg", mapOf(
        "mileage_km" to 101400, "owner_count" to 2, "body_type" to "Кроссовер",
        "trim" to "Комплектация XE с подогревом передних сидений, зеркал и ветрового стекла",
        "steering_side" to "left", "fuel_type" to "Бензин", "engine_volume_l" to 2,
        "power_hp" to 144, "transmission" to "Вариатор", "drive_type" to "Полный",
    ), note = "Что уточнить при повторном осмотре автомобиля" to
        "Сопоставить интервалы обслуживания в сервисной книжке, заказ-нарядах и отчёте. Записать, какие работы нужно сделать сразу после покупки и какие можно запланировать позже.\n\nНа тест-драйве отдельно проверить работу климатической установки, зеркал и обогревов. Уточнить, входят ли в комплект второй ключ и багажные аксессуары."),
)

internal fun decorateDemo(car: JsonObject) {
    val listing = car.getAsJsonObject("listing")
    val profile = profiles[listing.text("listing_id")] ?: return
    val photo = "file:///android_asset/demo/vehicles/${profile.photo}"
    listing.addProperty("image_url", photo)
    listing.add("image_urls", JsonParser.parseString(NextJson.encode(listOf(photo))))
    jsonObject(profile.characteristics).entrySet().forEach { listing.getAsJsonObject("characteristics").add(it.key, it.value) }
    profile.description?.let {
        listing.addProperty("description_status", "available")
        listing.addProperty("description", it)
    }
    profile.report?.let { car.addProperty("report_url", "https://reports.example.test/demo/$it") }
    profile.note?.takeIf { car.objects("notes").isEmpty() }?.let { (title, text) ->
        car.getAsJsonArray("notes").add(newPosition(mapOf("title" to title, "text" to text)))
    }
}
