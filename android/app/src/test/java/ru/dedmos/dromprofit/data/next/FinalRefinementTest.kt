package ru.dedmos.dromprofit.data.next

import com.google.gson.JsonParser
import org.junit.Assert.*
import org.junit.Test
import ru.dedmos.dromprofit.data.next.api.*
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.screens.next.benefitPill
import ru.dedmos.dromprofit.presentation.screens.next.expensePill
import ru.dedmos.dromprofit.presentation.screens.next.records.BodyCondition
import ru.dedmos.dromprofit.presentation.screens.next.records.bodyConditions
import ru.dedmos.dromprofit.presentation.screens.next.records.formSpec
import ru.dedmos.dromprofit.presentation.screens.next.records.toggleBodyCondition
import java.io.File

class FinalRefinementTest {
    private val vectors = JsonParser.parseString(
        File(requireNotNull(System.getProperty("dromProfitSharedFixtures")), "refinement-vectors.json").readText()
    ).asJsonObject

    @Test
    fun agreedWireVectorsUseStrictDecoding() {
        for (entry in vectors.getAsJsonArray("wire")) {
            val vector = entry.asJsonObject
            val schema = if (vector.get("schema").asString == "BodyPartInput") BodyPartInputDto::class.java else DefectInputDto::class.java
            val body = vector.get("body").toString()
            assertEquals(body, vector.get("valid").asBoolean, runCatching { ApiJson.read(body, schema) }.isSuccess)
        }
        val car = apiCarJson()
        car.getAsJsonArray("body_parts")[0].asJsonObject.remove("work_kind")
        assertThrows(IllegalArgumentException::class.java) { ApiJson.read(car.toString(), CarDetailDto::class.java) }
    }

    @Test
    fun bodyVectorsKeepVisualAndServerSummaryIndependent() {
        for (entry in vectors.getAsJsonArray("body")) {
            val vector = entry.asJsonObject
            val input = vector.getAsJsonObject("input")
            val expected = vector.getAsJsonObject("expected")
            if (!expected.has("visualStates")) continue
            val car = fixtures("import-clean-partial.json")
            projectDemo(car, changeDemo(car, WriteCommand("PUT", "api/cars/id/body/hood", NextJson.record(input.toString()))))
            val part = car.objects("body_parts").single { it.text("part_id") == "hood" }
            val colors = bodyConditions(part.text("status"), part.text("work_kind")).map {
                when (it) {
                    BodyCondition.ORIGINAL -> "clear"
                    BodyCondition.REPLACE -> "replacement_required"
                    else -> it.key
                }
            }
            assertEquals(expected.getAsJsonArray("visualStates").map { it.asString }, colors)
            assertEquals(expected.get("splitInHalves").asBoolean, colors.size == 2)
            val summary = car.getAsJsonObject("body_summary")
            for (key in listOf("checked_count", "normal_count", "painted_count", "replaced_count", "repair_count", "replacement_required_count")) {
                assertEquals(key, expected.get(key).asInt, summary.get(key).asInt)
            }
        }
    }

    @Test
    fun defectAndBodyFormsReuseLinkedEstimatesWithoutSendingASecondCommand() {
        val car = fixtures("import-clean-partial.json")
        fun apply(method: String, path: String, body: Map<String, Any?>) {
            projectDemo(car, changeDemo(car, WriteCommand(method, "api/cars/id/$path", body)))
        }
        apply("PUT", "body/hood", mapOf("status" to "painted", "work_kind" to "repair", "paint_thickness_um" to null, "estimated_work_amount" to 0L))
        val original = car.objects("expenses").single()
        val uiCar = NextJson.car(NextJson.record(car.toString()))
        val body = requireNotNull(formSpec(uiCar, "body", "hood"))
        val replace = toggleBodyCondition(body.defaults, BodyCondition.REPLACE)
        val request = requireNotNull(body.command(replace).body)
        assertFalse(request.containsKey("estimated_work_amount"))
        assertEquals(listOf(BodyCondition.PAINTED, BodyCondition.REPLACE), bodyConditions(replace["status"], replace["work_kind"]))
        apply("PUT", "body/hood", request)
        val after = car.objects("expenses").single()
        assertEquals(original.text("id"), after.text("id"))
        assertEquals(0L, after.money("amount"))
        assertTrue(after.text("title").orEmpty().startsWith("Замена"))
        assertTrue(after.flag("included"))
        assertTrue(requireNotNull(body.command(replace + ("amount" to "")).body).containsKey("estimated_work_amount"))
        apply("POST", "defects", mapOf("title" to "Синтетический недостаток", "severity" to "critical", "requires_remediation" to false))
        assertEquals("found", car.text("technical_status"))
        assertEquals(1, car.objects("expenses").size)
        val defect = car.objects("defects").single()
        apply("PUT", "defects/${defect.text("id")}", mapOf("title" to "Синтетический недостаток", "severity" to "critical", "requires_remediation" to true, "estimated_work_amount" to 0L))
        val beforeRemoval = car.deepCopy()
        apply("PUT", "defects/${defect.text("id")}", mapOf("title" to "Синтетический недостаток", "severity" to "critical", "requires_remediation" to false))
        assertEquals(0L, demoLosses(beforeRemoval, car, "api/cars/id/defects/${defect.text("id")}").single()["amount"])
        assertEquals(1, car.objects("defects").size)
    }

    @Test
    fun moneyPillsDistinguishNoDataAndZeroAndIgnoreExcludedItems() {
        val car = fixtures("import-clean-partial.json")
        fun current() = NextJson.car(NextJson.record(car.toString()))
        fun add(section: String, amount: Long?) {
            val command = WriteCommand("POST", "api/cars/id/$section", mapOf("title" to "Синтетическая запись", "amount" to amount))
            projectDemo(car, changeDemo(car, command))
        }
        projectDemo(car)
        assertEquals("+ Расходы", expensePill(current()).label)
        assertEquals("+ Преимущества", benefitPill(current()).label)
        add("expenses", null)
        assertEquals("Оценить расходы", expensePill(current()).label)
        add("expenses", 0)
        assertEquals("0 ₽", expensePill(current()).label)
        assertEquals("1 не оценено", expensePill(current()).detail)
        add("benefits", null)
        assertEquals("Преимущества", benefitPill(current()).label)
        add("benefits", 0)
        assertEquals("0 ₽", benefitPill(current()).label)
    }

    private fun fixtures(name: String) = JsonParser.parseString(
        File(requireNotNull(System.getProperty("dromProfitSharedFixtures")), name).readText()
    ).asJsonObject
}
