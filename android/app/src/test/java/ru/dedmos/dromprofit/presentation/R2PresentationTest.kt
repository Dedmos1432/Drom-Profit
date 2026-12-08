package ru.dedmos.dromprofit.presentation

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName
import org.junit.Assert.*
import org.junit.Test
import ru.dedmos.dromprofit.data.networkPhotoUrl
import ru.dedmos.dromprofit.data.next.api.*
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.presentation.screens.next.confirmationLosses
import ru.dedmos.dromprofit.presentation.screens.next.records.*
import ru.dedmos.dromprofit.presentation.viewmodels.comparisonErrorMessage
import java.io.File

class R2PresentationTest {
    @Test
    fun knownLossCategoriesAreFullyLocalizedAgainstTheGeneratedContract() {
        fun values(type: Class<*>): Set<String> = requireNotNull(type.enumConstants).map {
            requireNotNull(type.getField((it as Enum<*>).name).getAnnotation(SerializedName::class.java)).value
        }.toSet()
        assertEquals(values(LegalCheckCategoriesItem::class.java), legalNames.keys)
        assertEquals(values(UsageCheckCategoriesItem::class.java), usageNames.keys)
        assertEquals(legalNames.keys, legalLossNames.keys)
        assertEquals(usageNames.keys, usageLossNames.keys)
        assertEquals(values(BodyPartPartId::class.java), bodyPartNames.keys)
        for ((kind, names) in listOf("legal_category" to legalNames, "usage_category" to usageNames, "body_part" to bodyPartNames)) {
            for (key in names.keys) assertNotEquals(key, confirmationTitle(loss(kind, key, key)))
        }
        assertEquals("Залог", confirmationTitle(loss("legal_category", "pledge", "pledge")))
        assertEquals("Такси", confirmationTitle(loss("usage_category", "taxi", "taxi")))
        for (key in listOf("legal", "usage", "accidents", "technical", "legal.comment", "usage.comment")) {
            assertNotEquals("Результат проверки", confirmationTitle(loss("inspection", key, key)))
        }
        assertEquals("Комментарий к проверке", confirmationTitle(loss("inspection", "legal.comment", "Машинный заголовок")))
        assertEquals("Комментарий к проверке", confirmationTitle(loss("inspection", "usage.comment", "Машинный заголовок")))
        assertEquals("Результат проверки", confirmationTitle(loss("inspection", "new_check", "new_check")))
        val titledKinds = setOf("car", "defect", "accident", "expense", "benefit")
        assertEquals(values(LossItemKind::class.java), titledKinds + setOf("inspection", "body_part", "legal_category", "usage_category"))
        titledKinds.forEach { assertEquals("  Авторское название  ", confirmationTitle(loss(it, "id", "  Авторское название  "))) }
        assertEquals("Ремонт по словам продавца", confirmationTitle(loss("expense", "uuid", "Ремонт по словам продавца")))
        assertEquals("Юридический риск", confirmationTitle(loss("legal_category", "new_risk", "new_risk")))
        assertEquals("Связанная запись", confirmationTitle(loss("future_kind", "new_kind", "new_kind")))
    }

    @Test
    fun sharedConfirmationVectorsPreserveEveryServerItemAndHideCommentContents() {
        val fixtures = File(requireNotNull(System.getProperty("dromProfitSharedFixtures")))
        val vectors = JsonParser.parseString(fixtures.resolve("confirmation-plan-vectors.json").readText()).asJsonArray
        assertEquals(59, vectors.size())
        val commentKeys = mutableSetOf<String>()
        for (value in vectors) {
            val vector = value.asJsonObject
            val label = vector.get("id").asString
            val expected = vector.getAsJsonArray("losses")
            val payload = JsonObject().apply {
                addProperty("revision", 2L)
                add("items", expected)
                addProperty("before_total", 0L)
                addProperty("after_total", 0L)
                addProperty("confirmation_token", "synthetic-vector")
                addProperty("expires_at", "2026-12-07T04:00:00Z")
            }
            val plan = ApiJson.read(payload.toString(), ConfirmationDto::class.java).toDomain()
            val rows = confirmationLosses(plan, null)
            assertEquals(label, expected.size(), rows.size)
            for ((expectedLoss, row) in expected.zip(rows)) {
                val item = expectedLoss.asJsonObject
                val key = item.get("key").asString
                assertEquals(label, key, row.item.text("key"))
                assertEquals(label, item.get("kind").asString, row.item.text("kind"))
                assertEquals(label, item.get("amount").takeUnless { it.isJsonNull }?.asLong, row.item.long("amount"))
                assertEquals(label, item.get("included").takeUnless { it.isJsonNull }?.asBoolean, row.item["included"])
                if (key == "legal.comment" || key == "usage.comment") {
                    commentKeys += key
                    assertEquals(label, "Комментарий к проверке", confirmationTitle(row.item))
                    assertEquals("Комментарий к проверке", confirmationTitle(loss("inspection", key, "Скрытый текст")))
                }
            }
        }
        assertEquals(setOf("legal.comment", "usage.comment"), commentKeys)
    }

    @Test
    fun preservesTheBackendReasonAndRetryDelayForAllImportFailures() {
        for (code in listOf("invalid_url", "unsupported_source", "source_forbidden", "listing_unavailable",
            "duplicate_listing", "source_rate_limited", "edge_rate_limited", "source_unavailable")) {
            val error = ComparisonApiException(code, "Безопасная причина отказа", retryAfter = 13)
            assertEquals("Безопасная причина отказа Повторите через 13 сек.", comparisonErrorMessage(error))
        }
        assertFalse(comparisonErrorMessage(IllegalStateException("internal details")).contains("internal details"))
    }

    @Test
    fun allSixDemoImagesUseTheSameStandAndPreserveItsHttpsPort() {
        for (name in listOf("camry-xv50-silver.jpg", "mazda6-gj.jpg", "kia-optima-jf-2018.jpg",
            "accord-ix.jpg", "rav4-xa40.jpg", "x-trail-t32.jpg")) {
            val url = networkPhotoUrl("https://assets.example.test/demo/vehicles/$name", "https://drom-profit.ru:20449/api/")
            assertEquals("https://drom-profit.ru:20449/demo/vehicles/$name", url.toString())
        }
        for (url in listOf(
            "http://assets.example.test/demo/vehicles/camry-xv50-silver.jpg",
            "https://assets.example.test:444/demo/vehicles/camry-xv50-silver.jpg",
            "https://assets.example.test/demo/vehicles/missing.jpg",
            "https://assets.example.test/demo/vehicles/../vehicles/camry-xv50-silver.jpg",
            "https://assets.example.test/demo/vehicles/camry-xv50-silver.jpg?redirect=elsewhere",
            "https://assets.example.test.evil/demo/vehicles/camry-xv50-silver.jpg",
        )) assertNull(url, networkPhotoUrl(url, "https://drom-profit.ru:20449/"))
        val realPhoto = "https://s12.auto.drom.ru/photo/synthetic.jpg"
        assertEquals(realPhoto, networkPhotoUrl(realPhoto, "https://drom-profit.ru:20449/").toString())
    }

    private fun loss(kind: String, key: String, title: String) = RecordData(mapOf("kind" to kind, "key" to key, "title" to title))
}
