package ru.dedmos.dromprofit.presentation

import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.presentation.screens.next.records.NextBodyDiagram

class NextBodyDiagramTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun rendersApprovedBodyPathsAndSelectsPartOnAndroid() {
        var selected: String? = null
        compose.setContent {
            NextBodyDiagram(
                parts = listOf(RecordData(mapOf("part_id" to "hood", "status" to "painted", "work_kind" to "replace"))),
                onSelect = { selected = it },
            )
        }
        compose.waitUntil(timeoutMillis = 10_000) {
            compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Капот, Окрашена, Требуется замена"))
                .fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithContentDescription("Капот, Окрашена, Требуется замена").assertExists().performClick()
        compose.runOnIdle { assertEquals("hood", selected) }
    }
}
