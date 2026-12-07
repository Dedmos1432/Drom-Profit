package ru.dedmos.dromprofit.data.next

import androidx.room.Room
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import retrofit2.Retrofit
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.data.networkPhotoUrl
import ru.dedmos.dromprofit.data.showcasePhotoNames
import ru.dedmos.dromprofit.data.next.api.*
import ru.dedmos.dromprofit.domain.next.*

/** Opt-in acceptance against the separate R1 PostgreSQL/Nginx stand, through the production repository. */
class R2BackendAcceptanceTest {
    @Test
    fun allOperationsEconomicStatesReplayConfirmationAndSessionIsolation() = runBlocking {
        requireStand("r2Backend")
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = Room.inMemoryDatabaseBuilder(context, NextDatabase::class.java).build()
        val observed = mutableSetOf<String>()
        val lostResponses = mutableSetOf<String>()
        val repository = repository(database, observed, lostResponses)
        val other = repository(database, observed)
        try {
            assertTrue(repository.getCars().isEmpty())
            val cars = (1..6).map { index ->
                requireNotNull(send(repository, WriteCommand("POST", "api/cars/import",
                    mapOf("url" to "https://auto.drom.ru/demo/${990000000 + index}.html"))))
            }
            assertEquals(6, repository.getCars().size)
            var car = cars.first()
            assertEquals(car, repository.getCar(car.id))
            assertTrue(other.getCars().isEmpty())
            val foreign = runCatching { other.getCar(car.id) }.exceptionOrNull() as ComparisonApiException
            assertEquals("not_found", foreign.code)
            val foreignWrite = runCatching { other.execute(WriteAttempt(WriteCommand("POST", "api/cars/${car.id}/notes",
                mapOf("title" to null, "text" to "Чужая сессия"), car.id), revision = car.revision)) }
                .exceptionOrNull() as ComparisonApiException
            assertEquals("not_found", foreignWrite.code)

            suspend fun change(method: String, suffix: String, body: Map<String, Any?>? = null): CarDetail {
                val command = WriteCommand(method, "api/cars/${car.id}/$suffix", body, car.id)
                car = requireNotNull(send(repository, command, car.revision))
                assertEconomy(car)
                return car
            }

            change("PUT", "report", mapOf("url" to "https://reports.example.test/synthetic-r2"))
            change("DELETE", "report")
            change("PUT", "overrides/year", mapOf("value" to 2019L, "comment" to null))
            change("DELETE", "overrides/year")
            change("PUT", "negotiation", mapOf("negotiated_price" to car.listing.long("price")))
            assertEquals(0L, car.negotiation.long("seller_discount"))
            val unchanged = car.revision
            change("PUT", "negotiation", mapOf("negotiated_price" to car.listing.long("price")))
            assertEquals(unchanged, car.revision)
            change("PUT", "negotiation", mapOf("negotiated_price" to requireNotNull(car.listing.long("price")) - 50_000L))
            change("DELETE", "negotiation")

            change("PUT", "legal", mapOf("status" to "found", "categories" to listOf("pledge"), "comment" to "Синтетическая проверка"))
            val reset = WriteCommand("PUT", "api/cars/${car.id}/legal",
                mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null), car.id)
            val proposed = runCatching { repository.execute(WriteAttempt(reset, revision = car.revision)) }
                .exceptionOrNull() as ComparisonApiException
            assertEquals("confirmation_required", proposed.code)
            assertTrue(requireNotNull(proposed.confirmation).items.any { it.text("key") == "pledge" })
            val commentLoss = proposed.confirmation.items.single { it.text("key") == "legal.comment" }
            assertEquals("inspection", commentLoss.text("kind"))
            assertEquals("Комментарий к проверке", commentLoss.text("title"))
            assertNull(commentLoss.long("amount"))
            assertNull(commentLoss["included"])
            assertEquals("Синтетическая проверка", repository.getCar(car.id).legal.text("comment"))
            assertEquals("found", repository.getCar(car.id).legal.text("status"))
            car = requireNotNull(repository.execute(WriteAttempt(reset, revision = proposed.confirmation.revision,
                confirmationToken = proposed.confirmation.token)))
            assertEquals("unchecked", car.legal.text("status"))
            change("PUT", "usage", mapOf("status" to "found", "categories" to listOf("taxi"), "comment" to null))
            change("PUT", "usage", mapOf("status" to "unchecked", "categories" to emptyList<String>(), "comment" to null))

            change("PUT", "accident-status", mapOf("status" to "clear"))
            change("POST", "accidents", mapOf("date_or_period" to "2024", "description" to "Синтетическое ДТП", "severity" to "minor"))
            val accident = requireNotNull(car.accidents.single().text("id"))
            change("PUT", "accidents/$accident", mapOf("date_or_period" to "2025", "description" to "Уточнение", "severity" to "moderate"))
            change("DELETE", "accidents/$accident")
            change("PUT", "technical-status", mapOf("status" to "clear"))
            val automaticBenefit = requireNotNull(car.benefits.first { it.text("source_key") == "technical_clear" }.text("id"))
            change("PUT", "benefits/$automaticBenefit/amount", mapOf("amount" to 30_000L))
            change("PUT", "benefits/$automaticBenefit/inclusion", mapOf("included" to false))
            change("POST", "defects", mapOf("title" to "Тормоза R2", "comment" to null, "severity" to "minor"))
            val defect = requireNotNull(car.defects.single().text("id"))
            val linked = requireNotNull(car.expenses.first { it.text("technical_defect_id") == defect }.text("id"))
            assertTrue(car.economy.flag("is_provisional"))
            change("PUT", "expenses/$linked/amount", mapOf("amount" to 0L))
            assertFalse(car.economy.flag("is_provisional"))
            change("PUT", "expenses/$linked/amount", mapOf("amount" to 20_000L))
            change("PUT", "expenses/$linked/inclusion", mapOf("included" to false))
            change("PUT", "defects/$defect", mapOf("title" to "Тормоза уточнены", "comment" to "Запись R2", "severity" to "moderate"))
            change("DELETE", "defects/$defect")
            change("PUT", "body/hood", mapOf("status" to "painted", "repair_required" to true, "paint_thickness_um" to 215.5, "comment" to null))

            change("POST", "expenses", mapOf("title" to "Ручной расход R2", "amount" to null))
            val expense = requireNotNull(car.expenses.first { it.text("origin") == "manual" }.text("id"))
            change("PUT", "expenses/$expense", mapOf("title" to "Расход уточнён", "amount" to 5_000_000L))
            assertTrue(requireNotNull(car.economy.long("target_purchase_price")) < 0)
            change("DELETE", "expenses/$expense")
            change("POST", "benefits", mapOf("title" to "Ручное преимущество R2", "amount" to 5_000_000L))
            val benefit = requireNotNull(car.benefits.first { it.text("origin") == "manual" }.text("id"))
            assertTrue(requireNotNull(car.economy.long("comparison_total")) < 0)
            change("PUT", "benefits/$benefit", mapOf("title" to "Преимущество уточнено", "amount" to 10_000L))
            change("DELETE", "benefits/$benefit")
            change("POST", "notes", mapOf("title" to null, "text" to "Синтетическая заметка R2"))
            val note = requireNotNull(car.notes.single().text("id"))
            change("PUT", "notes/$note", mapOf("title" to "Заметка R2", "text" to "Сохранено после уточнения"))
            change("DELETE", "notes/$note")

            val outdated = WriteAttempt(WriteCommand("POST", "api/cars/${car.id}/notes",
                mapOf("title" to null, "text" to "Повтор R2"), car.id), revision = car.revision)
            lostResponses += outdated.key
            val lost = runCatching { repository.execute(outdated) }.exceptionOrNull() as ComparisonApiException
            assertEquals("network_error", lost.code)
            assertTrue(lost.uncertain)
            val first = requireNotNull(repository.execute(outdated))
            assertEquals(first, repository.execute(outdated))
            assertEquals(1, first.notes.size)
            val conflict = runCatching {
                repository.execute(outdated.copy(key = java.util.UUID.randomUUID().toString()))
            }.exceptionOrNull() as ComparisonApiException
            assertEquals("revision_conflict", conflict.code)
            car = repository.getCar(car.id)

            val live = requireNotNull(send(repository, WriteCommand("POST", "api/cars/import",
                mapOf("url" to "https://auto.drom.ru/example-city/example/hybrid/990100001.html"))))
            assertEquals("990100001", live.listing.text("listing_id"))
            assertEquals(7, repository.getCars().size)
            val deletion = WriteCommand("DELETE", "api/cars/${car.id}", carId = car.id)
            assertNull(send(repository, deletion, car.revision))
            assertEquals(6, repository.getCars().size)
            val deleted = runCatching { repository.getCar(car.id) }.exceptionOrNull() as ComparisonApiException
            assertEquals("not_found", deleted.code)
            val invalidated = runCatching { repository.execute(outdated) }.exceptionOrNull() as ComparisonApiException
            assertEquals("replay_invalidated", invalidated.code)
            assertFalse(repository.getCars().any { it.id == car.id })
            val businessOperations = apiOperations.filterNot { it.id == "recordAnalyticsEvents" }
            assertEquals(businessOperations.map { it.id }.toSet(), observed)
            println("R2_BACKEND 35/35 operations, economics, mixed import, ownership, replay and confirmation passed")
        } finally {
            database.close()
        }
    }

    @Test fun showcasePhotosAreFetchedOverVerifiedTls() {
        requireStand("r2Backend")
        val client = endpointClient()
        for (name in showcasePhotoNames) {
            val url = requireNotNull(networkPhotoUrl("https://assets.example.test/demo/vehicles/$name", BuildConfig.DROM_PROFIT_API_BASE_URL))
            assertEquals("drom-profit.ru", url.host)
            assertEquals(20449, url.port)
            client.newCall(okhttp3.Request.Builder().url(url).build()).execute().use { response ->
                assertEquals(200, response.code)
                val bytes = requireNotNull(response.body).bytes()
                assertTrue(name, bytes.size > 1000)
                val bitmap = android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                assertNotNull(name, bitmap)
                requireNotNull(bitmap).recycle()
            }
        }
        println("R2_PHOTOS 6/6 decoded through exact stand origin, port, SNI and private CA")
    }

    @Test fun redisUnavailableRetainsCrudAndDemoButRejectsLive() = runBlocking {
        requireStand("r2RedisDown")
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = Room.inMemoryDatabaseBuilder(context, NextDatabase::class.java).build()
        val repository = repository(database, mutableSetOf())
        try {
            assertTrue(repository.getCars().isEmpty())
            var car = requireNotNull(send(repository, WriteCommand("POST", "api/cars/import",
                mapOf("url" to "https://auto.drom.ru/demo/990000001.html"))))
            car = requireNotNull(send(repository, WriteCommand("POST", "api/cars/${car.id}/notes",
                mapOf("title" to null, "text" to "Redis остановлен, PostgreSQL доступен"), car.id), car.revision))
            assertEquals(1, repository.getCar(car.id).notes.size)
            send(repository, WriteCommand("POST", "api/cars/import", mapOf("url" to "https://auto.drom.ru/demo/990000002.html")))
            val denied = runCatching { repository.execute(WriteAttempt(WriteCommand("POST", "api/cars/import",
                mapOf("url" to "https://auto.drom.ru/example-city/example/hybrid/990100002.html")))) }
                .exceptionOrNull() as ComparisonApiException
            assertEquals(503, denied.status)
            assertEquals("source_unavailable", denied.code)
            assertTrue(requireNotNull(denied.message).isNotBlank())
            assertEquals(2, repository.getCars().size)
            println("R2_REDIS_DOWN read, note CRUD and demo imports passed; Live failed closed with source_unavailable")
        } finally { database.close() }
    }

    @Test fun configuredDemoOrLiveModeKeepsItsBoundary() = runBlocking {
        val mode = InstrumentationRegistry.getArguments().getString("r2Mode")
        assumeTrue(mode in setOf("demo", "live"))
        checkEndpoint()
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val database = Room.inMemoryDatabaseBuilder(context, NextDatabase::class.java).build()
        val repository = repository(database, mutableSetOf())
        val demo = "https://auto.drom.ru/demo/990000001.html"
        val live = "https://auto.drom.ru/example-city/example/hybrid/990100001.html"
        try {
            val rejected = if (mode == "demo") live else demo
            val denied = runCatching { send(repository, WriteCommand("POST", "api/cars/import", mapOf("url" to rejected))) }
                .exceptionOrNull() as ComparisonApiException
            assertEquals(400, denied.status)
            assertEquals("unsupported_source", denied.code)
            val accepted = if (mode == "demo") demo else live
            val car = requireNotNull(send(repository, WriteCommand("POST", "api/cars/import", mapOf("url" to accepted))))
            assertEquals(if (mode == "demo") "990000001" else "990100001", car.listing.text("listing_id"))
            assertEquals(1, repository.getCars().size)
            println("R2_MODE $mode accepted its own source and rejected the other source without fallback")
        } finally { database.close() }
    }

    private suspend fun send(repository: ComparisonRepository, command: WriteCommand, revision: Long? = null): CarDetail? {
        var attempt = WriteAttempt(command, revision = revision)
        repeat(4) {
            try {
                return repository.execute(attempt)
            } catch (error: ComparisonApiException) {
                val plan = error.confirmation
                when {
                    plan != null -> attempt = WriteAttempt(command, revision = plan.revision, confirmationToken = plan.token)
                    error.status == 429 && error.retryAfter != null -> delay(error.retryAfter * 1000L)
                    else -> throw error
                }
            }
        }
        error("Acceptance operation did not complete")
    }

    private fun repository(database: NextDatabase, observed: MutableSet<String>, lostResponses: MutableSet<String> = mutableSetOf()): NetworkComparisonRepository {
        val client = endpointClient().newBuilder().addInterceptor { chain ->
            val request = chain.request()
            assertEquals("android", request.header("X-Client-Platform"))
            val operation = apiOperations.single {
                it.method == request.method && runCatching { it.arguments(request.url.encodedPath) }.isSuccess
            }
            observed += operation.id
            val response = chain.proceed(request)
            if (response.isSuccessful && request.header("Idempotency-Key")?.let(lostResponses::remove) == true) {
                response.close()
                throw java.io.IOException("Synthetic loss after the R1 server committed the operation")
            }
            response
        }.build()
        val api = Retrofit.Builder().baseUrl(BuildConfig.DROM_PROFIT_API_BASE_URL).client(client)
            .addConverterFactory(ApiJson.converter).build().create(ComparisonApi::class.java)
        val token = object : TextFile {
            private var value: String? = null
            override fun readOrNull() = value
            override fun write(value: String) { this.value = value }
        }
        return NetworkComparisonRepository(api, token, database.snapshots(), "r2-acceptance")
    }

    private fun assertEconomy(car: CarDetail) {
        val p = requireNotNull(car.listing.long("price"))
        val q = car.negotiation.long("negotiated_price") ?: p
        val e = car.expenses.filter { it.flag("included") }.sumOf { it.long("amount") ?: 0L }
        val b = car.benefits.filter { it.flag("included") }.sumOf { it.long("amount") ?: 0L }
        assertEquals(q + e, car.economy.long("acquisition_cost"))
        assertEquals(q + e - b, car.economy.long("comparison_total"))
        assertEquals(p - e + b, car.economy.long("target_purchase_price"))
        assertEquals(q - (p - e + b), car.economy.long("target_price_gap"))
        assertEquals(b, car.economy.long("green_tag_amount"))
        assertEquals(car.expenses.any { it.flag("included") && it.long("amount") == null }, car.economy.flag("is_provisional"))
    }

    private fun requireStand(argument: String) {
        assumeTrue(InstrumentationRegistry.getArguments().getString(argument) == "true")
        checkEndpoint()
    }

    private fun checkEndpoint() {
        check(BuildConfig.DROM_PROFIT_API_BASE_URL == "https://drom-profit.ru:20449/")
        check(BuildConfig.DROM_PROFIT_TEST_IP == "10.0.2.2")
    }
}
