package ru.dedmos.dromprofit.presentation

import org.junit.Assert.assertEquals
import org.junit.Test
import ru.dedmos.dromprofit.data.next.api.ApiJson
import ru.dedmos.dromprofit.data.next.api.ConfirmationDto
import ru.dedmos.dromprofit.data.next.api.toDomain
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.presentation.screens.next.ConfirmationLoss
import ru.dedmos.dromprofit.presentation.screens.next.confirmationLosses

class NextConfirmationLossesTest {
    private val repair = loss("body_part", "hood")
    private val expense = loss("expense", "repair-1")
    private val inspection = loss("inspection", "technical")
    private val benefit = loss("benefit", "benefit-1")
    private val unrelated = loss("expense", "manual-1")
    private val plan = ConfirmationPlan(
        revision = 4,
        items = listOf(expense, repair, inspection, benefit, unrelated),
        beforeTotal = 520_000,
        afterTotal = 510_000,
        token = "synthetic-token",
        expiresAt = "2099-01-01T00:00:00Z",
    )
    private val car = CarDetail(
        mapOf(
            "id" to "car-1",
            "revision" to 4L,
            "expenses" to listOf(mapOf("id" to "repair-1", "body_part_id" to "hood")),
            "benefits" to listOf(mapOf("id" to "benefit-1", "source_key" to "technical_clear")),
        ),
    )

    @Test
    fun groupsLinkedLossesWithoutHidingUnrelatedItems() {
        assertEquals(
            listOf(
                ConfirmationLoss(repair, listOf(expense)),
                ConfirmationLoss(inspection, listOf(benefit)),
                ConfirmationLoss(unrelated),
            ),
            confirmationLosses(plan, car),
        )
    }

    @Test
    fun preservesServerItemsWhenCarRevisionDiffers() {
        val newerCar = car.copy(fields = car.fields + ("revision" to 5L))
        assertEquals(plan.items.map { ConfirmationLoss(it) }, confirmationLosses(plan, newerCar))
    }

    @Test
    fun typedPlanKeepsSameTitleDefectsAndTheirOwnAmountsAndCategories() {
        val decoded = ApiJson.read(
            """{"revision":4,"before_total":520000,"after_total":510000,"confirmation_token":"plan","expires_at":"2099-01-01T00:00:00Z","items":[
                {"kind":"expense","key":"e2","title":"Ремонт","amount":0,"included":false},
                {"kind":"expense","key":"e1","title":"Ремонт","amount":null,"included":true},
                {"kind":"expense","key":"e3","title":"Ремонт","amount":1000000000000,"included":true},
                {"kind":"defect","key":"d1","title":"Ремонт","amount":null,"included":null},
                {"kind":"defect","key":"d2","title":"Ремонт","amount":null,"included":null},
                {"kind":"defect","key":"d3","title":"Ремонт","amount":null,"included":null},
                {"kind":"inspection","key":"legal.comment","title":"Комментарий к проверке","amount":null,"included":null},
                {"kind":"legal_category","key":"pledge","title":"pledge","amount":null,"included":null},
                {"kind":"legal_category","key":"arrest","title":"arrest","amount":null,"included":null}
            ]}""", ConfirmationDto::class.java,
        ).toDomain()
        val card = car.copy(fields = car.fields + ("expenses" to (1..3).map {
            mapOf("id" to "e$it", "technical_defect_id" to "d$it", "title" to "Ремонт")
        }))
        val groups = confirmationLosses(decoded, card)
        assertEquals(listOf("d1", "d2", "d3", "legal.comment", "pledge", "arrest"), groups.map { it.item.text("key") })
        val expenses = groups.take(3).map { it.related.single() }
        assertEquals(listOf("e1", "e2", "e3"), expenses.map { it.text("key") })
        assertEquals(listOf(null, 0L, 1_000_000_000_000L), expenses.map { it.long("amount") })
        assertEquals(listOf(true, false, true), expenses.map { it["included"] })
        assertEquals(decoded.items.toSet(), groups.flatMap { listOf(it.item) + it.related }.toSet())
    }

    private fun loss(kind: String, key: String) = RecordData(mapOf("kind" to kind, "key" to key))
}
