package ru.dedmos.dromprofit.presentation

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.screens.next.NextOperationDialog
import ru.dedmos.dromprofit.presentation.screens.next.records.NextCarDialog
import ru.dedmos.dromprofit.presentation.screens.next.records.PriceAndNegotiation
import ru.dedmos.dromprofit.presentation.ui.theme.DromProfitTheme

class NextConfirmationAndPricesTest {
    @get:Rule val ui = createComposeRule()

    @Test fun removalDialogShowsAllCategoriesAndValuationsIncludingExcludedZero() {
        val items = listOf(
            loss("car", "car-1", "Toyota Camry"),
            loss("legal_category", "pledge", "pledge"),
            loss("legal_category", "arrest", "arrest"),
            loss("usage_category", "taxi", "taxi"),
            loss("inspection", "usage.comment", "Комментарий к проверке"),
            loss("defect", "d1", "Одинаковый дефект"),
            loss("defect", "d2", "Одинаковый дефект"),
            loss("expense", "e1", "Ремонт 1", included = true),
            loss("expense", "e2", "Ремонт 2", 0L, false),
            loss("benefit", "b1", "Проверка без замечаний", 12_000L, true),
        )
        val card = CarDetail(mapOf(
            "id" to "car-1", "revision" to 8L, "listing" to mapOf("brand" to "Toyota", "model" to "Camry"),
            "expenses" to listOf(
                mapOf("id" to "e1", "technical_defect_id" to "d1"),
                mapOf("id" to "e2", "technical_defect_id" to "d2"),
            ),
        ))
        val plan = ConfirmationPlan(8L, items, 900_000L, null, "test", "2099-01-01T00:00:00Z")
        var cancelled = 0
        ui.setContent {
            DromProfitTheme {
                NextOperationDialog(plan, card, null, true, false, null, { error("Unexpected confirmation") }, { cancelled++ })
            }
        }
        for (label in listOf("Залог", "Арест", "Такси", "Комментарий к проверке",
            "Связанный расход · Без суммы", "Связанный расход · 0 ₽ · Не учитывается")) {
            ui.onNodeWithText(label).performScrollTo().assertIsDisplayed()
        }
        ui.onNode(hasText("Преимущество · 12", substring = true)).performScrollTo().assertIsDisplayed()
        ui.onAllNodesWithText("Одинаковый дефект").assertCountEquals(2)
        ui.onNodeWithText("pledge").assertDoesNotExist()
        ui.onNodeWithText("taxi").assertDoesNotExist()
        ui.onNodeWithText("Отмена").performClick()
        ui.runOnIdle { assertEquals(1, cancelled) }
    }

    @Test fun negotiationDistinguishesNoDiscountZeroAndPositiveAndSuppressesNonpositiveTargetGap() {
        var card by mutableStateOf(card())
        var version by mutableStateOf(0)
        var command: WriteCommand? = null
        ui.setContent {
            DromProfitTheme {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    PriceAndNegotiation(card, version, false, {
                        command = it
                        card = card()
                        version++
                    }, {}, {})
                }
            }
        }
        ui.onNodeWithText("Скидка продавца", substring = true).assertDoesNotExist()
        ui.runOnIdle { card = card(900_000L, 0L); version++ }
        ui.onNodeWithText("Скидка продавца · 0 ₽").performScrollTo().assertIsDisplayed()
        ui.runOnIdle { card = card(899_999L, 1L); version++ }
        ui.onNodeWithText("Скидка продавца · 1 ₽").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Удалить указанную цену").performScrollTo().performClick()
        ui.runOnIdle { assertEquals("DELETE", command?.method) }
        ui.onNodeWithText("Скидка продавца", substring = true).assertDoesNotExist()
        for (target in listOf(0L, -1L)) {
            ui.runOnIdle { card = card(target = target); version++ }
            ui.onNodeWithText("Нет положительного ориентира").performScrollTo().assertIsDisplayed()
            ui.onNodeWithText("По цене объявления").assertDoesNotExist()
            ui.onNodeWithText("выше ориентира для торга", substring = true, ignoreCase = true).assertDoesNotExist()
        }
    }

    @Test fun firstDefectOnlyChangesStatusAfterPostAndCancellationSendsNothing() {
        var current by mutableStateOf(CarDetail(mapOf(
            "id" to "car-1", "revision" to 1L, "technical_status" to "unchecked",
            "listing" to mapOf("brand" to "Toyota", "model" to "Camry"),
        )))
        val sent = mutableListOf<WriteCommand>()
        ui.setContent {
            DromProfitTheme {
                NextCarDialog(current, "technical", false, null, { command, after ->
                    sent += command
                    val status = if (command.method == "POST") "found" else command.body?.get("status")
                    val defects = if (command.method == "POST") listOf(command.body.orEmpty() + ("id" to "defect-1"))
                        else emptyList()
                    current = CarDetail(current.fields + mapOf("technical_status" to status, "defects" to defects))
                    after()
                }, {})
            }
        }
        ui.onNodeWithText("Добавить недостаток").assertDoesNotExist()
        ui.onNodeWithText("Не проверено").performClick()
        ui.onNodeWithText("Обнаружены недостатки").performClick()
        ui.runOnIdle { assertEquals(emptyList<WriteCommand>(), sent) }
        ui.onNodeWithText("Отмена").performScrollTo().performClick()
        ui.onNodeWithText("Не проверено").assertExists()
        ui.runOnIdle { assertEquals(emptyList<WriteCommand>(), sent) }

        ui.onNodeWithText("Не проверено").performClick()
        ui.onNodeWithText("Без замечаний").performClick()
        ui.onNodeWithText("Без замечаний").assertExists()
        ui.runOnIdle { assertEquals("PUT", sent.single().method) }
        ui.onNodeWithText("Без замечаний").performClick()
        ui.onNodeWithText("Обнаружены недостатки").performClick()
        ui.onAllNodes(hasSetTextAction())[0].performScrollTo().performTextInput("Синтетический недостаток")
        ui.onNodeWithText("Сохранить").performScrollTo().performClick()
        ui.onNodeWithText("Добавить недостаток").assertExists()
        ui.runOnIdle {
            assertEquals(listOf("PUT", "POST"), sent.map(WriteCommand::method))
            assertEquals(false, sent.last().body?.get("requires_remediation"))
        }
    }

    private fun card(agreed: Long? = null, discount: Long? = null, target: Long = 900_000L) = CarDetail(mapOf(
        "id" to "car-1",
        "negotiation" to mapOf("negotiated_price" to agreed, "seller_discount" to discount),
        "economy" to mapOf("listing_price" to 900_000L, "target_purchase_price" to target,
            "target_price_gap" to (agreed ?: 900_000L) - target),
    ))

    private fun loss(kind: String, key: String, title: String, amount: Long? = null, included: Boolean? = null) =
        RecordData(mapOf("kind" to kind, "key" to key, "title" to title, "amount" to amount, "included" to included))
}
