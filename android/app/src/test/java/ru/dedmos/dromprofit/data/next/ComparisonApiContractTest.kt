package ru.dedmos.dromprofit.data.next

import com.sun.net.httpserver.HttpServer
import kotlinx.coroutines.test.runTest
import okhttp3.Dns
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.data.next.api.ApiJson
import java.io.IOException
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Proxy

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
            WriteCommand("PUT", "/api/cars/$ApiCarId/negotiation", mapOf("negotiated_price" to 2_270_000L), ApiCarId),
            key = "5a760955-83d6-43ae-bbdd-a54144700c87", revision = 7,
            confirmationToken = "confirmation-token",
        )
        assertEquals(2_270_000L, repository.execute(attempt)?.negotiation?.long("negotiated_price"))
        repository.execute(attempt)
        assertEquals(2, received.size)
        received.forEach {
            assertEquals("/prefix/api/cars/$ApiCarId/negotiation", it.url.encodedPath)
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
    fun workCommandsPreserveOmittedNullAndZeroAtRetrofitBoundary() = runTest {
        val sent = mutableListOf<Map<String, Any?>>()
        val repository = repository { request ->
            val buffer = Buffer()
            requireNotNull(request.body).writeTo(buffer)
            sent += NextJson.record(buffer.readUtf8())
            assertEquals("plan-1", request.header("X-Confirmation-Token"))
            assertEquals("7", request.header("X-Car-Revision"))
            200 to car
        }
        val base = mapOf("title" to "Синтетический недостаток", "severity" to "minor", "requires_remediation" to true)
        val path = "api/cars/$ApiCarId/defects/00000000-0000-4000-8000-000000000002"
        val estimates = listOf(base, base + ("estimated_work_amount" to null), base + ("estimated_work_amount" to 0L))
        for (body in estimates) {
            repository.execute(WriteAttempt(WriteCommand("PUT", path, body, ApiCarId), revision = 7, confirmationToken = "plan-1"))
        }
        assertEquals(estimates, sent)
        sent.clear()
        val part = mapOf("status" to "painted", "work_kind" to "replace", "paint_thickness_um" to null)
        val bodyEstimates = listOf(part, part + ("estimated_work_amount" to null), part + ("estimated_work_amount" to 0L))
        for (body in bodyEstimates) {
            repository.execute(WriteAttempt(WriteCommand("PUT", "api/cars/$ApiCarId/body/hood", body, ApiCarId),
                revision = 7, confirmationToken = "plan-1"))
        }
        assertEquals(bodyEstimates, sent)
    }

    @Test
    fun deletesNegotiationWithoutDeletingTheCar() = runTest {
        val repository = repository { request ->
            assertEquals("DELETE", request.method)
            assertEquals("/prefix/api/cars/$ApiCarId/negotiation", request.url.encodedPath)
            assertNull(request.body)
            200 to apiCarJson(null).toString()
        }
        val updated = requireNotNull(repository.execute(WriteAttempt(
            WriteCommand("DELETE", "api/cars/$ApiCarId/negotiation", carId = ApiCarId), revision = 8,
        )))
        assertEquals(ApiCarId, updated.id)
        assertNull(updated.negotiation.long("negotiated_price"))
        assertNull(updated.negotiation.long("seller_discount"))
        assertEquals(0L, updated.economy.long("target_price_gap"))
    }

    @Test
    fun confirmationPlanIsReadFromTopLevelServerEnvelope() = runTest {
        val repository = repository { 409 to """{
          "code":"confirmation_required","message":"Подтвердите изменение",
          "confirmation":{"revision":7,"items":[{"kind":"benefit","key":"benefit-1","title":"Люк","amount":1000000000000,"included":true}],
          "before_total":-999999999999,"after_total":null,"confirmation_token":"plan-1","expires_at":"2026-12-03T10:00:00Z"}}
        """ }
        val error = runCatching { repository.execute(WriteAttempt(WriteCommand("DELETE", "api/cars/$ApiCarId", carId = ApiCarId), revision = 7)) }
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
                WriteCommand("PUT", "api/cars/$ApiCarId/negotiation", mapOf("negotiated_price" to 500_000L), ApiCarId), revision = 7,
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

    @Test
    fun connectionRecoveryIsEnabledOnlyForGet() {
        val loopback = InetAddress.getByAddress(byteArrayOf(127, 0, 0, 1))
        val unavailable = InetAddress.getByAddress(byteArrayOf(127, 0, 0, 2))
        val server = HttpServer.create(InetSocketAddress(loopback, 0), 0)
        server.createContext("/") { exchange ->
            try {
                exchange.sendResponseHeaders(204, -1)
            } finally {
                exchange.close()
            }
        }
        server.start()
        try {
            val client = endpointClient().newBuilder()
                .proxy(Proxy.NO_PROXY)
                .dns(object : Dns {
                    override fun lookup(hostname: String): List<InetAddress> = listOf(unavailable, loopback)
                })
                .build()
            val calls = comparisonCalls(client)
            val request = Request.Builder().url("http://dromprofit.test:" + server.address.port + "/api/cars")
            val write = request.put("{}".toRequestBody("application/json".toMediaType())).build()
            assertThrows(IOException::class.java) { calls.newCall(write).execute().close() }
            calls.newCall(request.get().build()).execute().use { assertEquals(204, it.code) }
        } finally {
            server.stop(0)
        }
    }

    private fun repository(token: MemoryToken = MemoryToken("saved"), respond: (okhttp3.Request) -> Pair<Int, String>): NetworkComparisonRepository {
        val client = OkHttpClient.Builder().addInterceptor { chain ->
            val (status, body) = respond(chain.request())
            Response.Builder().request(chain.request()).protocol(Protocol.HTTP_1_1).code(status).message("Test")
                .body(body.toResponseBody("application/json".toMediaType())).build()
        }.build()
        val api = Retrofit.Builder().baseUrl("https://example.test/prefix/").client(client)
            .addConverterFactory(ApiJson.converter).build().create(NextApi::class.java)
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

    private val car = apiCarJson().toString()
}
