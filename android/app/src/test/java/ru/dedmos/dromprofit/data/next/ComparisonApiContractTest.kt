package ru.dedmos.dromprofit.data.next

import kotlinx.coroutines.test.runTest
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand

class ComparisonApiContractTest {
    @Test
    fun preservesIntegerMoneyAndRejectsFractionalOrExponentIntegers() {
        val data = NextJson.record("""{"amount":1000000000000,"comparison_total":-999999999999,"revision":9007199254740991}""")
        assertEquals(1_000_000_000_000L, data["amount"])
        assertEquals(-999_999_999_999L, data["comparison_total"])
        assertEquals(9_007_199_254_740_991L, data["revision"])
        for (payload in listOf(
            """{"amount":1.5}""", """{"revision":1e3}""", """{"amount":"5"}""",
            """{"negotiated_price":850000.0}""", """{"seller_discount":"50000"}""",
            """{"target_purchase_price":75e4}""", """{"target_price_gap":1.5}""",
        )) {
            assertTrue(payload, runCatching { NextJson.record(payload) }.isFailure)
        }
    }

    @Test
    fun writesUseCurrentRoutesAndRetryHeadersWithoutChangingTheAttempt() = runTest {
        val received = mutableListOf<okhttp3.Request>()
        val repository = repository { request ->
            received += request
            200 to car
        }
        val attempt = WriteAttempt(
            WriteCommand("PUT", "/api/cars/car-1/negotiation", mapOf("negotiated_price" to 2_270_000L), "car-1"),
            key = "5a760955-83d6-43ae-bbdd-a54144700c87", revision = 7,
            confirmationToken = "confirmation-token",
        )
        assertEquals(2_270_000L, repository.execute(attempt)?.negotiation?.long("negotiated_price"))
        repository.execute(attempt)
        assertEquals(2, received.size)
        received.forEach {
            assertEquals("/prefix/api/cars/car-1/negotiation", it.url.encodedPath)
            assertEquals("PUT", it.method)
            assertEquals("Bearer saved", it.header("Authorization"))
            assertEquals(attempt.key, it.header("Idempotency-Key"))
            assertEquals("7", it.header("X-Car-Revision"))
            assertEquals("confirmation-token", it.header("X-Confirmation-Token"))
            val bytes = Buffer()
            requireNotNull(it.body).writeTo(bytes)
            assertEquals(mapOf("negotiated_price" to 2_270_000L), NextJson.record(bytes.readUtf8()))
        }
    }

    @Test
    fun deletesNegotiationWithoutDeletingTheCar() = runTest {
        val repository = repository { request ->
            assertEquals("DELETE", request.method)
            assertEquals("/prefix/api/cars/car-1/negotiation", request.url.encodedPath)
            assertNull(request.body)
            200 to """{"id":"car-1","revision":9,"listing":{"price":2300000},
                "negotiation":{"negotiated_price":null,"seller_discount":null},
                "economy":{"purchase_price":2300000,"target_purchase_price":2350000,"target_price_gap":-50000}}"""
        }
        val updated = requireNotNull(repository.execute(WriteAttempt(
            WriteCommand("DELETE", "api/cars/car-1/negotiation", carId = "car-1"), revision = 8,
        )))
        assertEquals("car-1", updated.id)
        assertNull(updated.negotiation.long("negotiated_price"))
        assertEquals(-50_000L, updated.economy.long("target_price_gap"))
    }

    @Test
    fun confirmationPlanIsReadFromTopLevelServerEnvelope() = runTest {
        val repository = repository { 409 to """{
          "code":"confirmation_required","message":"Подтвердите изменение",
          "confirmation":{"revision":7,"items":[{"kind":"benefit","key":"benefit-1","title":"Люк","amount":1000000000000,"included":true}],
          "before_total":-999999999999,"after_total":null,"confirmation_token":"plan-1","expires_at":"2026-12-03T10:00:00Z"}}
        """ }
        val error = runCatching { repository.execute(WriteAttempt(WriteCommand("DELETE", "api/cars/car-1", carId = "car-1"), revision = 7)) }
            .exceptionOrNull() as ComparisonApiException
        assertEquals("confirmation_required", error.code)
        assertEquals(-999_999_999_999L, error.confirmation?.beforeTotal)
        assertEquals(1_000_000_000_000L, error.confirmation?.items?.single()?.long("amount"))
        assertNull(error.confirmation?.afterTotal)
        assertEquals("plan-1", error.confirmation?.token)
    }

    @Test
    fun emptySuccessfulRecordWriteDoesNotRemoveTheCar() = runTest {
        val repository = repository { 204 to "" }
        val error = runCatching {
            repository.execute(WriteAttempt(
                WriteCommand("PUT", "api/cars/car-1/negotiation", mapOf("negotiated_price" to 500_000L), "car-1"), revision = 7,
            ))
        }.exceptionOrNull() as ComparisonApiException
        assertEquals("invalid_response", error.code)
        assertTrue(error.uncertain)
    }

    @Test
    fun rejectedSessionIsReplacedOnlyAfterExplicitRestart() = runTest {
        val token = MemoryToken("saved")
        var issued = 0
        val repository = repository(token) { request ->
            if (request.url.encodedPath.endsWith("/session")) {
                issued++
                201 to """{"token":"new","token_type":"bearer"}"""
            } else if (request.header("Authorization") == "Bearer saved") {
                401 to """{"code":"unauthorized","message":"Требуется сессия"}"""
            } else 200 to "[]"
        }
        assertTrue(runCatching { repository.getCars() }.isFailure)
        assertEquals(0, issued)
        assertEquals("saved", token.value)
        assertTrue(repository.requiresNewSession.value)
        repository.restartSession()
        assertEquals("new", token.value)
        assertFalse(repository.requiresNewSession.value)
        assertEquals(1, issued)
        assertTrue(repository.getCars().isEmpty())
    }

    private fun repository(token: MemoryToken = MemoryToken("saved"), respond: (okhttp3.Request) -> Pair<Int, String>): NetworkComparisonRepository {
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val (status, body) = respond(chain.request())
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(status).message("Test")
                .body(body.toResponseBody("application/json".toMediaType())).build()
        }.build()
        val api = Retrofit.Builder().baseUrl("https://example.test/prefix/").client(client).build().create(NextApi::class.java)
        return NetworkComparisonRepository(api, token, MemorySnapshots(), "test")
    }

    private class MemoryToken(var value: String?) : TextFile {
        override fun readOrNull() = value
        override fun write(value: String) { this.value = value }
    }

    private class MemorySnapshots : NextSnapshotDao {
        private val entries = mutableMapOf<String, String>()
        override suspend fun read(scope: String) = entries[scope]
        override suspend fun save(snapshot: NextSnapshot) { entries[snapshot.scope] = snapshot.payload }
        override suspend fun clear(scope: String) { entries.remove(scope) }
    }

    private val car = """{"id":"car-1","revision":8,"listing":{"price":2300000},
        "negotiation":{"negotiated_price":2270000,"seller_discount":30000},
        "economy":{"comparison_total":2270000,"purchase_price":2270000,"target_purchase_price":2300000,"target_price_gap":-30000}}"""
}
