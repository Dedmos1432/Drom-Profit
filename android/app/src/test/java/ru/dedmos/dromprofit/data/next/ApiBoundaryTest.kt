package ru.dedmos.dromprofit.data.next

import com.google.gson.*
import com.google.gson.annotations.SerializedName
import kotlinx.coroutines.test.runTest
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.*
import org.junit.Test
import retrofit2.Retrofit
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.data.next.api.*
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand
import java.io.File
import java.security.MessageDigest

class ApiBoundaryTest {
    @Test
    fun allThirtyFiveOperationsUseTheirContractMethodPathBodyAndHeaders() = runTest {
        assertEquals(36, apiOperations.size)
        val businessOperations = apiOperations.filterNot { it.id == "recordAnalyticsEvents" }
        assertEquals(35, businessOperations.size)
        for (operation in businessOperations) {
            val path = operation.path.replace("{car_id}", ApiCarId)
                .replace("{item_id}", "00000000-0000-4000-8000-000000000002")
                .replace("{field}", "year").replace("{part_id}", "hood")
            val body = operation.bodyType?.let(::sample)
            var calls = 0
            val client = OkHttpClient.Builder().addInterceptor { chain ->
                calls++
                val request = chain.request()
                assertEquals(operation.id, operation.method, request.method)
                assertEquals(operation.id, "/$path", request.url.encodedPath)
                assertEquals("android", request.header("X-Client-Platform"))
                if (operation.id != "createSession") assertEquals("Bearer synthetic-token", request.header("Authorization"))
                if (operation.method != "GET" && operation.id != "createSession") {
                    assertNotNull(operation.id, request.header("Idempotency-Key"))
                    if (operation.id != "importCar") assertEquals("8", request.header("X-Car-Revision"))
                }
                if (body != null) {
                    val buffer = Buffer()
                    requireNotNull(request.body).writeTo(buffer)
                    val sent = JsonParser.parseString(buffer.readUtf8()).asJsonObject
                    assertEquals(operation.id, body, sent)
                } else {
                    // Retrofit supplies an empty body for bodyless POST/PUT operations.
                    assertTrue(operation.id, request.body == null || request.body?.contentLength() == 0L)
                }
                val response = when (operation.id) {
                    "createSession" -> """{"token":"synthetic-token","token_type":"bearer"}"""
                    "listCars" -> "[${apiCarJson()}]"
                    "deleteCar" -> ""
                    else -> apiCarJson().toString()
                }
                Response.Builder().request(request).protocol(Protocol.HTTP_1_1)
                    .code(operation.status).message("Contract test")
                    .body(response.toResponseBody("application/json".toMediaType())).build()
            }.build()
            val api = Retrofit.Builder().baseUrl("https://drom-profit.ru/").client(client)
                .addConverterFactory(ApiJson.converter).validateEagerly(true).build().create(ComparisonApi::class.java)
            val token = object : TextFile {
                override fun readOrNull() = "synthetic-token"
                override fun write(value: String) { assertEquals("synthetic-token", value) }
            }
            val repository = NetworkComparisonRepository(api, token, Snapshots(), "contract")
            when (operation.id) {
                "createSession" -> repository.restartSession()
                "listCars" -> assertEquals(ApiCarId, repository.getCars().single().id)
                "getCar" -> assertEquals(ApiCarId, repository.getCar(ApiCarId).id)
                else -> {
                    val command = WriteCommand(operation.method, path, body?.let { NextJson.record(it.toString()) },
                        ApiCarId.takeUnless { operation.id == "importCar" })
                    val result = repository.execute(WriteAttempt(command, revision = 8.takeUnless { operation.id == "importCar" }?.toLong()))
                    if (operation.id == "deleteCar") assertNull(result) else assertEquals(ApiCarId, result?.id)
                }
            }
            assertEquals(operation.id, 1, calls)
        }
    }

    @Test
    fun typedAnalyticsIsSeparateFromCarWritesAndAcceptsAnEmpty204() = runTest {
        val json = """{"version":1,"platform":"android","events":[{"id":"00000000-0000-4000-8000-000000000001","occurred_at":"2026-12-07T04:00:00Z","event":"app_opened"}]}"""
        val dto = ApiJson.read(json, AnalyticsBatchDto::class.java)
        assertEquals(1L, dto.version)
        assertFalse(apiOperations.single { it.id == "recordAnalyticsEvents" }.isCarWrite)
        for (invalid in listOf(json.replace(":1,", ":2,"), json.replace(":1,", ":1.0,"),
            json.replace(":1,", ":" + '"' + "1" + '"' + ","),
            """{"version":1,"platform":"android","events":[]}""")) {
            assertTrue(runCatching { ApiJson.read(invalid, AnalyticsBatchDto::class.java) }.isFailure)
        }
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val request = chain.request()
            assertEquals("/api/analytics/events", request.url.encodedPath)
            assertEquals("POST", request.method)
            assertEquals("android", request.header("X-Client-Platform"))
            assertEquals("Bearer synthetic-token", request.header("Authorization"))
            assertNull(request.header("Idempotency-Key"))
            assertNull(request.header("X-Car-Revision"))
            Response.Builder().request(request).protocol(Protocol.HTTP_1_1).code(204).message("No Content")
                .body("".toResponseBody()).build()
        }.build()
        val api = Retrofit.Builder().baseUrl("https://drom-profit.ru/").client(client)
            .addConverterFactory(ApiJson.converter).validateEagerly(true).build().create(ComparisonApi::class.java)
        val result = api.recordAnalyticsEvents(mapOf("Authorization" to "Bearer synthetic-token"), dto)
        assertEquals(204, result.code())
        assertNull(result.body())
    }

    @Test
    fun generatedModelsAreBoundToTheCurrentOpenApiText() {
        val fixtures = File(requireNotNull(System.getProperty("dromProfitSharedFixtures")))
        val bytes = requireNotNull(fixtures.parentFile).resolve("openapi.yaml").readText().replace("\r\n", "\n").toByteArray(Charsets.UTF_8)
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        assertEquals("Run android/tools/generate_api.py", apiSchemaSha256, hash)
    }

    @Test
    fun realR1ResponsePreservesIntegersNullsEnumsAndNestedModels() {
        val car = ApiJson.read(apiCarJson(null).toString(), CarDetailDto::class.java)
        assertEquals(ApiCarId, car.id)
        assertEquals(2_300_000L, car.economy.listing_price)
        assertNull(car.negotiation.negotiated_price)
        assertEquals("drom", ApiJson.tree(car.listing.source).asString)
        val exact = ApiJson.read("""{"amount":1000000000000}""", LinkedAmountInputDto::class.java)
        assertEquals(1_000_000_000_000L, exact.amount)
        for (body in listOf("""{"amount":1.0}""", """{"amount":1e3}""", """{"amount":"5"}""", """{"amount":-1}""")) {
            assertTrue(body, runCatching { ApiJson.read(body, LinkedAmountInputDto::class.java) }.isFailure)
        }
        val mutations = listOf<(JsonObject) -> Unit>(
            { it.remove("report_url") },
            { it.addProperty("revision", "8") },
            { it.addProperty("accident_status", "unknown_future_value") },
            { it.getAsJsonObject("listing").remove("image_urls") },
        )
        for (mutate in mutations) {
            assertTrue(runCatching { ApiJson.read(apiCarJson().apply(mutate).toString(), CarDetailDto::class.java) }.isFailure)
        }
    }

    @Test
    fun explicitNullAndMissingAmountsDifferWhileOptionalCommentCanBeOmitted() {
        assertNull(ApiJson.read("""{"amount":null}""", LinkedAmountInputDto::class.java).amount)
        assertTrue(runCatching { ApiJson.read("{}", LinkedAmountInputDto::class.java) }.isFailure)
        val absent = ApiJson.read("""{"value":2018}""", OverrideInputDto::class.java)
        val clear = ApiJson.read("""{"value":2018,"comment":null}""", OverrideInputDto::class.java)
        assertEquals(absent, clear)
        assertTrue(ApiJson.tree(clear).asJsonObject.get("comment").isJsonNull)
        assertTrue(runCatching { ApiJson.validateOverride("year", "2018") }.isFailure)
        assertTrue(runCatching { ApiJson.validateOverride("year", 2018.5) }.isFailure)
        assertTrue(runCatching { ApiJson.validateOverride("steering_side", "centre") }.isFailure)
    }

    private fun sample(type: Class<*>): JsonObject = JsonObject().apply {
        type.declaredFields.filter { it.isAnnotationPresent(ApiField::class.java) }.forEach { field ->
            val rule = requireNotNull(field.getAnnotation(ApiField::class.java))
            val value = when {
                rule.nullable -> JsonNull.INSTANCE
                field.type.isEnum -> {
                    val constant = requireNotNull(field.type.enumConstants).first() as Enum<*>
                    JsonPrimitive(requireNotNull(field.type.getField(constant.name).getAnnotation(SerializedName::class.java)).value)
                }
                rule.kind == "array" -> JsonArray()
                rule.kind == "boolean" -> JsonPrimitive(false)
                rule.kind == "integer" -> JsonPrimitive(1L)
                rule.kind == "scalar" -> JsonPrimitive(2018L)
                rule.pattern.contains("https") -> JsonPrimitive("https://reports.example.test/synthetic-r2")
                else -> JsonPrimitive("Синтетическое значение")
            }
            add(field.name, value)
        }
    }

    private class Snapshots : NextSnapshotDao {
        private val entries = mutableMapOf<String, String>()
        override suspend fun read(scope: String) = entries[scope]
        override suspend fun save(snapshot: NextSnapshot) { entries[snapshot.scope] = snapshot.payload }
        override suspend fun clear(scope: String) { entries.remove(scope) }
    }
}
