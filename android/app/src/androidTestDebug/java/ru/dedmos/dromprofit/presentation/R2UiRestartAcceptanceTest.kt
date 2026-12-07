package ru.dedmos.dromprofit.presentation

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.espresso.Espresso
import kotlinx.coroutines.runBlocking
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.data.next.nextDatabase
import ru.dedmos.dromprofit.data.next.networkComparisonRepository
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand

/** Run after a real adb force-stop between phases, never clears the saved session. */
class R2UiRestartAcceptanceTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test fun revisionConflictPreservesTheVisibleDraftAndAllowsExplicitResubmission() {
        requirePhase("conflict")
        await { exists("7 автомобилей") }
        ui.onAllNodesWithText("Все записи").onFirst().performScrollTo().performClick()
        ui.onNodeWithContentDescription("Разделы записей").performClick()
        ui.onAllNodesWithText("Текстовые заметки").onLast().performScrollTo().performClick()
        ui.onNodeWithText("Добавить заметку").performScrollTo().performClick()
        val field = ui.onNode(hasSetTextAction() and hasText("Текст заметки"))
        field.performScrollTo().performTextReplacement("Черновик конфликта UI R2")
        Espresso.closeSoftKeyboard()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = nextDatabase(context)
        try {
            runBlocking {
                val repository = networkComparisonRepository(context, database)
                val car = repository.getCars().first { it.listing.text("model") == "Camry" }
                repository.execute(WriteAttempt(WriteCommand("POST", "api/cars/${car.id}/notes",
                    mapOf("title" to null, "text" to "Конкурентная запись UI R2"), car.id), revision = car.revision))
            }
            ui.onNodeWithText("Сохранить").performScrollTo().performClick()
            await { exists("Данные изменились. Проверьте обновлённые сведения и повторите действие.") }
            field.assertTextContains("Черновик конфликта UI R2")
            ui.onNodeWithText("Сохранить").performScrollTo().performClick()
            await { exists("Черновик конфликта UI R2") && ui.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().isEmpty() }
            ui.onNodeWithContentDescription("Закрыть").performClick()
            println("R2_UI_CONFLICT visible draft preserved after real stale revision; explicit resubmission passed")
        } finally { database.close() }
    }

    @Test fun sessionAndNoteSurviveProcessRestartThenCarIsDeleted() {
        requirePhase("verify-and-delete")
        await { exists("7 автомобилей") }
        ui.onAllNodesWithText("Все записи").onFirst().performScrollTo().performClick()
        await { exists("Все записи") }
        ui.onAllNodesWithText("Перезапуск UI R2").onLast().performScrollTo().assertExists()
        ui.onNodeWithContentDescription("Закрыть").performClick()
        ui.onNodeWithContentDescription("Действия для Toyota Camry").performScrollTo().performClick()
        ui.onNodeWithText("Удалить автомобиль").performClick()
        await { exists("Удалить автомобиль?") }
        ui.onNodeWithText("Удалить").performClick()
        await { exists("6 автомобилей") }
        println("R2_UI_RESTART saved session, seven cards and note survived process restart; confirmed car deletion passed")
    }

    @Test fun deletedCarStaysAbsentAfterAnotherProcessRestart() {
        requirePhase("verify-deleted")
        await { exists("6 автомобилей") }
        ui.onNodeWithContentDescription("Действия для Toyota Camry").assertDoesNotExist()
        println("R2_UI_RESTART deleted car remained absent after another process restart")
    }

    private fun requirePhase(phase: String) {
        assumeTrue(InstrumentationRegistry.getArguments().getString("r2Restart") == phase)
        check(BuildConfig.DROM_PROFIT_API_BASE_URL == "https://drom-profit.ru:20449/")
        check(BuildConfig.DROM_PROFIT_TEST_IP == "10.0.2.2")
    }

    private fun exists(text: String) = ui.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun await(predicate: () -> Boolean) = ui.waitUntil(10_000, predicate)
}
