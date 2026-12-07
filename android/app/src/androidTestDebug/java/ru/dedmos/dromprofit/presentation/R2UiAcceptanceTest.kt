package ru.dedmos.dromprofit.presentation

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.espresso.Espresso
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.data.next.nextDatabase
import ru.dedmos.dromprofit.data.next.networkComparisonRepository
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand
import java.io.File

/** Explicitly enabled only on the isolated R1 stand, with an empty app data directory. */
class R2UiAcceptanceTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test fun r3LocalizedPlansCancelAndRecoverFromStaleConfirmation() {
        val profile = InstrumentationRegistry.getArguments().getString("r3Ui")
        assumeTrue(profile in setOf("r1", "fix"))
        check(BuildConfig.DROM_PROFIT_API_BASE_URL == "https://drom-profit.ru:20449/")
        check(BuildConfig.DROM_PROFIT_TEST_IP == "10.0.2.2")
        importUrl("https://auto.drom.ru/demo/990000001.html")
        click("Добавить информацию", first = true)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = nextDatabase(context)
        val repository = networkComparisonRepository(context, database)
        try {
            for ((sectionName, heading, category, label) in listOf(
                listOf("Юридическая информация", "Обнаружены риски", "Наличие залога", "Залог"),
                listOf("История эксплуатации", "Выявлены особенности", "Использование в такси", "Такси"),
            )) {
                val legal = sectionName == "Юридическая информация"
                val comment = "Синтетический комментарий R3"
                section(sectionName)
                click("Не проверено")
                click(heading, scroll = false)
                click(category)
                input("Комментарий (необязательно)", comment)
                save()
                click(heading)
                click("Не проверено", scroll = false)
                click("Сохранить")
                await { exists("Изменить результат проверки?") }
                node(label).performScrollTo().assertIsDisplayed()
                val commentLoss = node("Комментарий к проверке")
                if (profile == "fix") commentLoss.performScrollTo().assertIsDisplayed() else commentLoss.assertDoesNotExist()
                snapshot("r3-$profile-${if (legal) "pledge" else "taxi"}")
                click("Отмена", scroll = false)
                await { !exists("Изменить результат проверки?") }
                val saved = runBlocking { repository.getCars().single() }
                val check = if (legal) saved.legal else saved.usage
                assertEquals("found", check.text("status"))
                assertEquals(listOf(if (legal) "pledge" else "taxi"), check.strings("categories"))
                assertEquals(comment, check.text("comment"))

                click("Сохранить")
                await { exists("Изменить результат проверки?") }
                if (legal) {
                    runBlocking {
                        repository.execute(WriteAttempt(WriteCommand("POST", "api/cars/${saved.id}/notes",
                            mapOf("title" to null, "text" to "Конкурентная заметка R3"), saved.id), revision = saved.revision))
                    }
                    click("Изменить статус", scroll = false)
                    await { exists("Данные изменились. Проверьте обновлённые сведения и повторите действие.") }
                    node("Не проверено").assertExists()
                    assertEquals("found", runBlocking { repository.getCar(saved.id) }.legal.text("status"))
                    click("Сохранить")
                    await { exists("Изменить результат проверки?") }
                    node(label).assertExists()
                }
                click("Изменить статус", scroll = false)
                settled()
                val updated = runBlocking { repository.getCar(saved.id) }
                assertEquals("unchecked", (if (legal) updated.legal else updated.usage).text("status"))
                assertTrue(updated.notes.any { it.text("text") == "Конкурентная заметка R3" })
            }
            println("R3_UI $profile: pledge, taxi, cancel, stale token, draft and explicit reconfirmation verified")
        } finally {
            database.close()
        }
    }

    @Test fun mobileFormsPersistThroughTheRealBackend() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("r2Ui") == "true")
        check(BuildConfig.DROM_PROFIT_API_BASE_URL == "https://drom-profit.ru:20449/")
        check(BuildConfig.DROM_PROFIT_TEST_IP == "10.0.2.2")
        try {
            for (index in 1..6) importUrl("https://auto.drom.ru/demo/${990000000 + index}.html")
            await { listOf("Toyota Camry", "Mazda 6", "Kia Optima", "Honda Accord", "Toyota RAV4", "Nissan X-Trail").all(::existsDescription) }
            snapshot("comparison-six")

            node("+ Добавить ссылку", first = true).performScrollTo().performClick()
            input("Ссылка на отчёт", "https://reports.example.test/synthetic-mobile-r2")
            save()
            await { ui.onAllNodesWithContentDescription("Закрыть").fetchSemanticsNodes().isEmpty() }
            node(if (exists("Все записи")) "Все записи" else "Добавить информацию", first = true)
                .performScrollTo().performClick()
            await { existsDescription("Разделы записей") }

            section("Уточнения")
            click("Выберите значение")
            click("Год выпуска", scroll = false)
            input("Год выпуска", "2019")
            save()

            section("ДТП")
            click("Добавить ДТП")
            input("Дата или период (необязательно)", "2024")
            input("Описание повреждений (необязательно)", "Синтетическое ДТП UI R2")
            save()
            await { exists("Синтетическое ДТП UI R2", substring = true) }

            section("Юридическая информация")
            click("Не проверено")
            click("Обнаружены риски", scroll = false)
            click("Наличие залога")
            save()
            click("Обнаружены риски")
            click("Не проверено", scroll = false)
            click("Сохранить")
            await { exists("Изменить результат проверки?") }
            node("Залог").assertExists()
            snapshot("confirmation-localized")
            click("Отмена", scroll = false)
            await { !exists("Изменить результат проверки?") }
            click("Сохранить")
            await { exists("Изменить результат проверки?") }
            click("Изменить статус", scroll = false)
            settled()
            node("Не проверено").assertExists()

            section("История эксплуатации")
            click("Не проверено")
            click("Выявлены особенности", scroll = false)
            click("Использование в такси")
            save()

            section("Состояние кузова")
            ui.onNodeWithContentDescription("Капот, Не проверено").performScrollTo().performClick()
            click("Не проверено")
            click("Окрашена", scroll = false)
            click("Требуется ремонт")
            input("Толщина ЛКП, мкм (необязательно)", "215.5")
            save()

            section("Тех. состояние")
            click("Добавить недостаток")
            input("Название недостатка", "Тормоза UI R2")
            save()
            await { exists("Тормоза UI R2") }

            section("Расходы")
            click("Тормоза UI R2")
            input("Предполагаемая стоимость, ₽ (необязательно)", "20000")
            save()
            click("Не учитывать", first = true)
            settled()
            click("Учитывать", first = true)
            settled()
            click("Добавить расход")
            input("Название", "Шины UI R2")
            input("Предполагаемая стоимость, ₽ (необязательно)", "10000")
            save()
            await { exists("Шины UI R2") }

            section("Преимущества")
            click("Добавить преимущество")
            input("Название", "Комплект UI R2")
            input("Персональная ценность, ₽ (необязательно)", "5000")
            save()
            await { exists("Комплект UI R2") }

            section("Текстовые заметки")
            click("Добавить заметку")
            input("Заголовок (необязательно)", "Перезапуск UI R2")
            input("Текст заметки", "Сохранено через настоящий Backend R1")
            save()
            await { exists("Перезапуск UI R2") }

            section("Цена и торг")
            input("Цена после переговоров, ₽", "2200000")
            node("Предпросмотр · цена ещё не сохранена").assertExists()
            save()
            snapshot("negotiation-economy")
            section("Все записи")
            node("Перезапуск UI R2").performScrollTo().assertExists()
            ui.onNodeWithContentDescription("Закрыть").performClick()
            importUrl("https://auto.drom.ru/example-city/example/hybrid/990100002.html")
            snapshot("showcase-mixed")
            ui.activityRule.scenario.recreate()
            await { exists("Toyota Camry") }
            snapshot("activity-restored")
            println("R2_UI imported six demo + synthetic Live; report, overrides, accidents, legal, usage, body, linked/manual expenses, inclusion, benefit, note, negotiation, confirmation/cancel and recreation passed")
        } catch (failure: Throwable) {
            snapshot("ui-failure")
            failure.printStackTrace()
            runCatching { ui.onAllNodes(isRoot(), useUnmergedTree = true).onLast().printToLog("R2_UI") }
            throw failure
        }
    }

    private fun importUrl(url: String) {
        await { exists("Добавить по ссылке") || exists("Добавить") }
        click(if (exists("Добавить по ссылке")) "Добавить по ссылке" else "Добавить", scroll = false)
        input("Ссылка на объявление", url)
        click("Добавить в сравнение")
        await { !exists("Добавить автомобиль") }
    }

    private fun section(name: String) {
        settled()
        ui.onNodeWithContentDescription("Разделы записей").performClick()
        click(name, scroll = false)
        await { !exists("Разделы записей") }
    }

    private fun input(label: String, value: String) {
        val field = ui.onNode(hasSetTextAction() and hasText(label))
        field.performScrollTo().performTextReplacement(value)
        ui.waitForIdle()
        Espresso.closeSoftKeyboard()
    }

    private fun save() {
        click("Сохранить")
        settled()
    }

    private fun settled() = await {
        !exists("Сохраняем изменения…") &&
            ui.onAllNodes(hasText("Сохранить") and isEnabled()).fetchSemanticsNodes().isEmpty()
    }

    private fun click(text: String, scroll: Boolean = true, first: Boolean = false) {
        await { exists(text) }
        val target = node(text, first)
        if (scroll) target.performScrollTo()
        target.performClick()
    }

    private fun node(text: String, first: Boolean = false): SemanticsNodeInteraction {
        val matches = ui.onAllNodesWithText(text)
        return if (first) matches.onFirst() else matches.onLast()
    }

    private fun exists(text: String, substring: Boolean = false) =
        ui.onAllNodesWithText(text, substring = substring).fetchSemanticsNodes().isNotEmpty()

    private fun existsDescription(text: String) =
        ui.onAllNodesWithContentDescription(text).fetchSemanticsNodes().isNotEmpty()

    private fun await(predicate: () -> Boolean) = ui.waitUntil(timeoutMillis = 10_000, condition = predicate)

    private fun snapshot(name: String) {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(context.getExternalFilesDir(null), "r2-previews").apply { mkdirs() }
        InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()?.let { bitmap ->
            File(directory, "$name.png").outputStream().use { bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
            bitmap.recycle()
        }
    }
}
