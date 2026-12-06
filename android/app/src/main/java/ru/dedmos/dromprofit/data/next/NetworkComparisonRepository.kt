package ru.dedmos.dromprofit.data.next

import android.content.Context
import android.util.AtomicFile
import androidx.room.Room
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.HeaderMap
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Url
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.data.PrivateTextFile
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.data.local.sha256
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

internal interface NextApi {
    @POST("api/session") suspend fun createSession(): Response<ResponseBody>
    @GET("api/cars") suspend fun getCars(@HeaderMap headers: Map<String, String>): Response<ResponseBody>
    @POST suspend fun post(@Url path: String, @HeaderMap headers: Map<String, String>, @Body body: RequestBody): Response<ResponseBody>
    @PUT suspend fun put(@Url path: String, @HeaderMap headers: Map<String, String>, @Body body: RequestBody): Response<ResponseBody>
    @DELETE suspend fun delete(@Url path: String, @HeaderMap headers: Map<String, String>): Response<ResponseBody>
}

internal class NetworkComparisonRepository(
    private val api: NextApi?,
    private val tokenFile: TextFile?,
    private val snapshots: NextSnapshotDao,
    private val endpoint: String,
) : ComparisonRepository {
    override val isDemo = false
    private val rejected = MutableStateFlow(false)
    override val requiresNewSession = rejected.asStateFlow()
    private val mutex = Mutex()

    override suspend fun getCars(): List<CarDetail> = request { service ->
        val token = token(service)
        val response = service.getCars(headers(token))
        val payload = read(response, token) ?: error("Missing car list")
        require(response.code() == 200)
        val cars = NextJson.cars(payload)
        snapshots.save(NextSnapshot(scope(token), NextJson.encode(cars.map(CarDetail::fields))))
        cars
    }

    override suspend fun execute(attempt: WriteAttempt): CarDetail? = request { service ->
        if (System.currentTimeMillis() - attempt.startedAt >= 86_400_000L) {
            throw ComparisonApiException("replay_expired", "Срок повтора истёк. Обновите данные и повторите действие.")
        }
        val token = token(service)
        val command = attempt.command
        val path = command.path.trimStart('/')
        require(path.startsWith("api/cars/") && !path.contains("..") && !path.contains("://"))
        val headers = headers(token).toMutableMap().apply {
            put("Idempotency-Key", attempt.key)
            attempt.revision?.let { put("X-Car-Revision", it.toString()) }
            attempt.confirmationToken?.let { put("X-Confirmation-Token", it) }
        }
        val body = NextJson.encode(command.body ?: emptyMap<String, Any?>())
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        val response = when (command.method.uppercase()) {
            "POST" -> service.post(path, headers, body)
            "PUT" -> service.put(path, headers, body)
            "DELETE" -> service.delete(path, headers)
            else -> throw IllegalArgumentException("Unsupported write method")
        }
        val payload = read(response, token)
        val deleting = command.method.equals("DELETE", true) && path.split('/').size == 3
        val expectedStatus = when {
            deleting -> 204
            command.method.equals("POST", true) -> 201
            else -> 200
        }
        require(response.code() == expectedStatus)
        require(deleting || payload != null)
        val car = payload?.let { NextJson.car(NextJson.record(it)) }
        val current = snapshots.read(scope(token))?.let(NextJson::cars).orEmpty()
        val targetId = command.carId ?: path.split('/').getOrNull(2)
        val revised = if (car == null) current.filterNot { it.id == targetId } else {
            if (current.none { it.id == car.id }) current + car
            else current.map { if (it.id == car.id && it.revision < car.revision) car else it }
        }
        snapshots.save(NextSnapshot(scope(token), NextJson.encode(revised.map(CarDetail::fields))))
        car
    }

    override suspend fun restartSession() = request { service ->
        val oldToken = tokenFile?.readOrNull()
        createToken(service)
        oldToken?.let { snapshots.clear(scope(it)) }
        rejected.value = false
    }

    private fun headers(token: String) = mapOf("Authorization" to "Bearer $token", "Accept" to "application/json")
    private fun scope(token: String) = endpoint + "/" + token.sha256()
    private suspend fun token(service: NextApi): String = tokenFile?.readOrNull()?.takeIf(String::isNotBlank)
        ?: createToken(service)

    private suspend fun createToken(service: NextApi): String {
        val result = RecordData(NextJson.record(requireNotNull(read(service.createSession(), null))))
        val token = requireNotNull(result.text("token"))
        require(result.text("token_type") == "bearer" && token.isNotBlank() && token.all { it in '!'..'~' })
        checkNotNull(tokenFile).write(token)
        return token
    }

    private fun read(response: Response<ResponseBody>, token: String?): String? {
        val text = (if (response.isSuccessful) response.body() else response.errorBody())?.use { it.string() }
        if (response.isSuccessful) return text?.takeIf(String::isNotBlank)
        if (response.code() == 401 && token != null) rejected.value = true
        val error = runCatching { RecordData(NextJson.record(text.orEmpty())) }.getOrDefault(RecordData())
        val confirmation = error.record("confirmation").takeIf { response.code() == 409 && it.fields.isNotEmpty() }
            ?.let { plan ->
                runCatching {
                    ConfirmationPlan(
                        requireNotNull(plan.long("revision")), plan.records("items"),
                        requireNotNull(plan.long("before_total")), plan.long("after_total"),
                        requireNotNull(plan.text("confirmation_token")), requireNotNull(plan.text("expires_at")),
                    )
                }.getOrNull()
            }
        val code = error.text("code") ?: "http_${response.code()}"
        throw ComparisonApiException(
            code = code,
            message = error.text("message") ?: "Сервер не смог выполнить запрос.",
            status = response.code(), confirmation = confirmation,
            retryAfter = response.headers()["Retry-After"]?.toIntOrNull()?.takeIf { it > 0 },
            uncertain = response.code() >= 500 || code == "operation_in_progress",
            fieldErrors = error.records("field_errors"),
        )
    }

    private suspend fun <T> request(block: suspend (NextApi) -> T): T = withContext(Dispatchers.IO) {
        mutex.withLock {
            val service = api ?: throw ComparisonApiException("configuration", "Адрес сервера Drom Profit не настроен.")
            try {
                block(service)
            } catch (error: CancellationException) {
                throw error
            } catch (error: ComparisonApiException) {
                throw error
            } catch (error: IOException) {
                throw ComparisonApiException("network_error", "Не удалось связаться с сервером.", uncertain = true, cause = error)
            } catch (error: Exception) {
                throw ComparisonApiException("invalid_response", "Не удалось прочитать ответ сервера.", uncertain = true, cause = error)
            }
        }
    }
}

internal fun nextDatabase(context: Context): NextDatabase = Room.databaseBuilder(
    context, NextDatabase::class.java, "comparison-mvp-1.db",
).build()

internal fun networkComparisonRepository(context: Context, database: NextDatabase): ComparisonRepository {
    val baseUrl = (BuildConfig.DROM_PROFIT_API_BASE_URL.trimEnd('/') + "/").toHttpUrlOrNull()
    if (baseUrl == null ||
        (!baseUrl.isHttps && (!BuildConfig.DEBUG || baseUrl.host !in setOf("10.0.2.2", "127.0.0.1")))
    ) {
        return NetworkComparisonRepository(null, null, database.snapshots(), "unconfigured")
    }
    val endpoint = baseUrl.toString().sha256()
    val client = OkHttpClient.Builder().followRedirects(false).followSslRedirects(false)
        .retryOnConnectionFailure(false).callTimeout(35, TimeUnit.SECONDS).build()
    val api = Retrofit.Builder().baseUrl(baseUrl).client(client).validateEagerly(true).build().create(NextApi::class.java)
    val token = PrivateTextFile(AtomicFile(File(context.noBackupFilesDir, "session-$endpoint")))
    return NetworkComparisonRepository(api, token, database.snapshots(), endpoint)
}
