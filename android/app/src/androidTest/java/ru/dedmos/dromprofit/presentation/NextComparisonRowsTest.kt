package ru.dedmos.dromprofit.presentation

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Rule
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.presentation.screens.next.ComparisonRow
import ru.dedmos.dromprofit.presentation.screens.next.ComparisonRowExpansion
import ru.dedmos.dromprofit.presentation.screens.next.NextComparisonTable
import ru.dedmos.dromprofit.presentation.screens.next.money
import ru.dedmos.dromprofit.presentation.ui.theme.DromProfitTheme

class NextComparisonRowsTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun everyRowCanCollapseAndExpandFromItsLabel() {
        showTable(ComparisonRowExpansion().apply { expandAll() })

        for (row in ComparisonRow.entries) {
            val label = compose.onNodeWithText(row.label)
            label.performScrollTo().assert(expanded).performClick()
            label.assert(collapsed).performClick()
            label.assert(expanded)
        }
    }

    @Test
    fun inspectionTableDistinguishesUncheckedClearAndFound() {
        var status by mutableStateOf("unchecked")
        val expansion = ComparisonRowExpansion().apply { expandAll() }
        compose.setContent {
            DromProfitTheme {
                NextComparisonTable(
                    cars = listOf(car.copy(fields = car.fields + mapOf(
                        "accident_status" to status,
                        "accidents" to if (status == "found") listOf(mapOf("severity" to "minor")) else emptyList(),
                    ))),
                    importedCarId = null, modifier = Modifier.fillMaxSize(), headerExpanded = true,
                    hiddenRows = emptyList(), expansion = expansion,
                    onToggleHeader = {}, onShowRows = {}, open = { _, _ -> },
                )
            }
        }
        compose.onNodeWithText(ComparisonRow.ACCIDENTS.label).performScrollTo()
        compose.onNodeWithText("Не обнаружены").assertDoesNotExist()
        compose.runOnIdle { status = "clear" }
        compose.onNodeWithText("Не обнаружены").assertExists()
        compose.onNodeWithText("Некритичные · 1").assertDoesNotExist()
        compose.runOnIdle { status = "found" }
        compose.onNodeWithText("Не обнаружены").assertDoesNotExist()
        compose.onNodeWithText("Некритичные · 1").assertExists()
    }

    @Test
    fun collapsedRowsHideValuesAndKeepTheirOwnStateWhenParentIsReopened() {
        val expansion = ComparisonRowExpansion()
        showTable(expansion)
        compose.onNodeWithText("Автомобили").performClick().assert(collapsed)
        compose.onNodeWithText("Тестовый город").assertDoesNotExist()
        compose.onNodeWithText("Toyota Camry").assertExists()
        compose.onNodeWithText("Автомобили").performClick()
        compose.onNodeWithText("Тестовый город").assertExists()

        val total = compose.onNodeWithText(ComparisonRow.ECONOMY.label)
        compose.onNodeWithText("Детали стоимости").performScrollTo().performClick()
        val target = compose.onNodeWithText(ComparisonRow.TARGET_PRICE.label)
        target.performScrollTo().performClick()
        compose.onNodeWithText(money(750_000L)).assertDoesNotExist()

        total.performScrollTo().performClick()
        compose.onNodeWithText(money(1_000_000L)).assertDoesNotExist()
        target.assertDoesNotExist()
        total.performClick()
        target.performScrollTo().assert(collapsed).performClick()
        compose.onNodeWithText(money(750_000L)).assertExists()

        compose.runOnIdle { expansion.collapseAll() }
        compose.onNodeWithText(money(1_000_000L)).assertDoesNotExist()
        total.assert(collapsed)
        compose.runOnIdle { expansion.expandAll() }
        target.assert(expanded)
        compose.onNodeWithText(money(750_000L)).assertExists()
    }

    private fun showTable(expansion: ComparisonRowExpansion) {
        compose.setContent {
            var headerExpanded by remember { mutableStateOf(true) }
            DromProfitTheme {
                NextComparisonTable(
                    cars = listOf(car),
                    importedCarId = null,
                    modifier = Modifier.fillMaxSize(),
                    headerExpanded = headerExpanded,
                    hiddenRows = emptyList(),
                    expansion = expansion,
                    onToggleHeader = { headerExpanded = !headerExpanded },
                    onShowRows = {},
                    open = { _, _ -> },
                )
            }
        }
    }

    private val expanded = SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, "Развёрнуто")
    private val collapsed = SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, "Свёрнуто")
    private val car = CarDetail(mapOf(
        "id" to "row-test",
        "listing" to mapOf("brand" to "Toyota", "model" to "Camry"),
        "effective_characteristics" to mapOf("city" to "Тестовый город"),
        "negotiation" to mapOf("negotiated_price" to 850_000L, "seller_discount" to 50_000L),
        "economy" to mapOf(
            "listing_price" to 900_000L,
            "purchase_price" to 850_000L,
            "expenses_total" to 170_000L,
            "benefits_total" to 20_000L,
            "comparison_total" to 1_000_000L,
            "target_purchase_price" to 750_000L,
            "target_price_gap" to 100_000L,
        ),
    ))
}
