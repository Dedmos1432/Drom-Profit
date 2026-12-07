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
import okhttp3.Call
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import retrofit2.Response
import retrofit2.Retrofit
import ru.dedmos.dromprofit.BuildConfig
import ru.dedmos.dromprofit.data.PrivateTextFile
import ru.dedmos.dromprofit.data.TextFile
import ru.dedmos.dromprofit.data.local.sha256
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import ru.dedmos.dromprofit.data.next.api.*
import java.io.File
import java.io.IOException

internal typealias NextApi = ComparisonApi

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
        val cars = requireNotNull(read(service.listCars(headers(token)), token, 200)).map { it.toDomain() }
        snapshots.save(NextSnapshot(scope(token), NextJson.encode(cars.map(CarDetail::fields))))
        cars
    }

    override suspend fun getCar(id: String): CarDetail = request { service ->
        val token = token(service)
        requireNotNull(read(service.getCar(id, headers(token)), token, 200)).toDomain()
    }

    override suspend fun execute(attempt: WriteAttempt): CarDetail? = request { service ->
        if (System.currentTimeMillis() - attempt.startedAt >= 86_400_000L) {
            throw ComparisonApiException("replay_expired", "Срок повтора истёк. Обновите данные и повторите действие.")
        }
        val token = token(service)
        val command = attempt.command
        val operation = try {
            apiOperations.single { it.method == command.method.uppercase() && runCatching { it.arguments(command.path) }.isSuccess }
                .also {
                    require(it.id != "createSession" && it.method != "GET")
                    require(it.bodyType != null || command.body == null)
                    it.arguments(command.path)["car_id"]?.let { id -> require(id == command.carId) }
                    require(it.id == "importCar" || attempt.revision != null)
                    if (it.id == "putOverride") {
                        ApiJson.validateOverride(it.arguments(command.path).getValue("field"), command.body?.get("value"))
                    }
                }
        } catch (error: Exception) {
            throw ApiRequestException(error)
        }
        val headers = headers(token).toMutableMap().apply {
            put("Idempotency-Key", attempt.key)
            attempt.revision?.let { put("X-Car-Revision", it.toString()) }
            attempt.confirmationToken?.let { put("X-Confirmation-Token", it) }
        }
        val payload = read(service.write(operation, command, headers), token, operation.status)
        val deleting = operation.id == "deleteCar"
        val car = if (deleting) null else (payload as CarDetailDto).toDomain()
        val current = snapshots.read(scope(token))?.let(NextJson::cars).orEmpty()
        val targetId = command.carId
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
        val result = requireNotNull(read(service.createSession(), null, 201))
        val token = result.token
        require(result.token_type == SessionTokenType.BEARER && token.isNotBlank() && token.all { it in '!'..'~' })
        checkNotNull(tokenFile).write(token)
        return token
    }

    private fun <T> read(response: Response<T>, token: String?, status: Int): T? {
        if (response.isSuccessful) {
            require(response.code() == status)
            return if (status == 204) null else requireNotNull(response.body())
        }
        if (response.code() == 401 && token != null) rejected.value = true
        val text = response.errorBody()?.use { it.string() }.orEmpty()
        val error = runCatching { ApiJson.read(text, ErrorDto::class.java) }.getOrNull()
        val confirmation = error?.confirmation?.takeIf { response.code() == 409 }?.toDomain()
        val code = error?.code ?: "http_${response.code()}"
        require(code != "confirmation_required" || confirmation != null)
        throw ComparisonApiException(
            code = code,
            message = error?.message ?: "Сервер не смог выполнить запрос.",
            status = response.code(), confirmation = confirmation,
            retryAfter = response.headers()["Retry-After"]?.toIntOrNull()?.takeIf { it > 0 },
            uncertain = response.code() >= 500 || code == "operation_in_progress",
            fieldErrors = error?.field_errors.orEmpty().map { it.toDomain() },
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
            } catch (error: ApiRequestException) {
                throw ComparisonApiException("validation_error", requireNotNull(error.message), cause = error)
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
    val client = endpointClient()
    val readClient = client.newBuilder().retryOnConnectionFailure(true).build()
    val calls = Call.Factory { request ->
        if (request.method == "GET") readClient.newCall(request) else client.newCall(request)
    }
    val api = Retrofit.Builder().baseUrl(baseUrl).callFactory(calls).addConverterFactory(ApiJson.converter)
        .validateEagerly(true).build().create(NextApi::class.java)
    val token = PrivateTextFile(AtomicFile(File(context.noBackupFilesDir, "session-$endpoint")))
    return NetworkComparisonRepository(api, token, database.snapshots(), endpoint)
}
