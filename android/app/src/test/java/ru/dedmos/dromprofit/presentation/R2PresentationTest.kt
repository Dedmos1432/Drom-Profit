package ru.dedmos.dromprofit.presentation

import com.google.gson.annotations.SerializedName
import org.junit.Assert.*
import org.junit.Test
import ru.dedmos.dromprofit.data.networkPhotoUrl
import ru.dedmos.dromprofit.data.next.api.*
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.presentation.screens.next.records.*
import ru.dedmos.dromprofit.presentation.viewmodels.comparisonErrorMessage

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
