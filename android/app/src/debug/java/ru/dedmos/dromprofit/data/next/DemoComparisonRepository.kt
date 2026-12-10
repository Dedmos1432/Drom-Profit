package ru.dedmos.dromprofit.data.next

import android.content.res.AssetManager
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.ComparisonApiException
import ru.dedmos.dromprofit.domain.next.ComparisonRepository
import ru.dedmos.dromprofit.domain.next.ConfirmationPlan
import ru.dedmos.dromprofit.domain.next.RecordData
import ru.dedmos.dromprofit.domain.next.WriteAttempt
import java.net.URI
import java.time.Instant
import java.util.UUID

internal class DemoComparisonRepository(
    private val assets: AssetManager,
    private val snapshots: NextSnapshotDao,
    private val scenario: String,
) : ComparisonRepository {
    override val isDemo = true
    override val requiresNewSession = MutableStateFlow(false).asStateFlow()
    private val mutex = Mutex()
    private val scope = "demo/next/$scenario"
    private var listRetried = false

    override suspend fun getCars(): List<CarDetail> = locked {
        if (scenario == "list-error" && !listRetried) {
            listRetried = true
            throw demoError("internal_error", "Не удалось загрузить сравнение. Повторите запрос.", 500)
        }
        load().objects("cars").map(::toCar)
    }

    override suspend fun restartSession() = locked {
        snapshots.clear(scope)
        listRetried = false
    }

    override suspend fun execute(attempt: WriteAttempt): CarDetail? = locked {
        val now = System.currentTimeMillis()
        if (now - attempt.startedAt >= ReplayWindow) throw demoError("replay_expired", "Срок повтора истёк. Проверьте обновлённые данные.")
        val data = load()
        val replay = data.getAsJsonObject("replay")
        val plans = data.getAsJsonObject("plans")
        val command = attempt.command
        val path = command.path.trim('/')
        val digest = NextJson.encode(listOf(command.method.uppercase(), path, command.body, attempt.revision))
        val fingerprint = NextJson.encode(listOf(digest, attempt.confirmationToken))
        replay.getAsJsonObject(attempt.key)?.takeIf { it.money("expires") > now }?.let { previous ->
            if (previous.text("fingerprint") != fingerprint) throw demoError("idempotency_conflict", "Этот ключ использован для другой команды.")
            if (previous.flag("invalidated")) throw demoError("replay_invalidated", "Автомобиль уже удалён.")
            return@locked previous.get("result")?.takeUnless { it.isJsonNull }?.asJsonObject?.let(::toCar)
        }
        val cars = data.objects("cars").toMutableList()
        fun saveResult(carId: String, result: JsonObject?): CarDetail? {
            replay.add(attempt.key, jsonObject(mapOf(
                "fingerprint" to fingerprint, "expires" to now + ReplayWindow,
                "carId" to carId, "result" to result,
            )))
            data.add("cars", JsonParser.parseString(NextJson.encode(cars)))
            return result?.let(::toCar)
        }
        if (path == "api/cars/import") {
            val id = normalizeListing(command.body?.get("url") as? String)
            if (cars.any { it.getAsJsonObject("listing").text("listing_id") == id }) throw demoError("duplicate_listing", "Этот автомобиль уже добавлен в сравнение.")
            val errors = mapOf(
                "990000901" to Triple("missing_price", "Не удалось получить цену автомобиля.", 422),
                "990000902" to Triple("source_rate_limited", "Источник временно ограничил загрузку.", 429),
                "990000903" to Triple("source_forbidden", "Источник не разрешил загрузку.", 403),
                "990000904" to Triple("source_unavailable", "Источник временно недоступен.", 503),
                "990000905" to Triple("source_invalid_response", "Не удалось прочитать объявление.", 502),
                "990000906" to Triple("source_identity_mismatch", "Источник вернул другое объявление.", 502),
            )
            errors[id]?.let { (code, message, status) -> throw ComparisonApiException(code, message, status, retryAfter = 12.takeIf { status == 429 }, uncertain = status >= 500) }
            val listing = readAsset("import-snapshots.json").asJsonArray.map { it.asJsonObject }
                .firstOrNull { it.text("listing_id") == id }?.deepCopy()
                ?: throw demoError("listing_unavailable", "Объявление недоступно в демонстрационном источнике.", 404)
            val imported = readAsset("import-clean-partial.json").asJsonObject.deepCopy().apply {
                addProperty("id", UUID.randomUUID().toString())
                addProperty("revision", 1)
                addProperty("created_at", Instant.now().toString())
                add("listing", listing)
            }
            decorateDemo(imported)
            projectDemo(imported)
            cars += imported
            val result = saveResult(requireNotNull(imported.text("id")), imported)
            save(data)
            return@locked result
        }
        val carId = command.carId ?: path.split('/').getOrNull(2)
        val index = cars.indexOfFirst { it.text("id") == carId }
        if (index < 0) throw demoError("not_found", "Автомобиль не найден.", 404)
        val current = cars[index]
        if (current.money("revision") != attempt.revision) throw demoError("revision_conflict", "Данные изменились. Проверьте новые значения и повторите действие.")
        val deleting = command.method.equals("DELETE", true) && path.split('/').size == 3
        val updated = if (deleting) null else current.deepCopy().apply {
            projectDemo(this, changeDemo(this, command))
        }
        val losses = demoLosses(current, updated, path)
        val plan = attempt.confirmationToken?.let(plans::getAsJsonObject)
        if (losses.isNotEmpty() && (plan == null || plan.text("digest") != digest || plan.money("expires") <= now)) {
            val token = UUID.randomUUID().toString()
            val expires = now + 300_000L
            plans.add(token, jsonObject(mapOf("digest" to digest, "expires" to expires)))
            save(data)
            throw ComparisonApiException(
                "confirmation_required", "Подтвердите изменение связанных записей.", 409,
                ConfirmationPlan(current.money("revision"), losses.map(::RecordData), current.getAsJsonObject("economy").money("comparison_total"),
                    updated?.getAsJsonObject("economy")?.money("comparison_total"), token, Instant.ofEpochMilli(expires).toString()),
            )
        }
        if (updated == null) {
            cars.removeAt(index)
            replay.entrySet().forEach { entry -> if (entry.value.asJsonObject.text("carId") == carId) entry.value.asJsonObject.addProperty("invalidated", true) }
        } else {
            if (updated != current) updated.addProperty("revision", current.money("revision") + 1)
            cars[index] = updated
        }
        val result = saveResult(requireNotNull(carId), updated)
        save(data)
        result
    }

    private suspend fun load(): JsonObject {
        snapshots.read(scope)?.let { stored ->
            val data = JsonParser.parseString(stored).asJsonObject
            var upgraded = false
            data.objects("cars").forEach {
                if (!it.has("negotiation")) {
                    projectDemo(it)
                    upgraded = true
                } else if (upgradeDemoResponse(it)) {
                    upgraded = true
                }
            }
            data.getAsJsonObject("replay").entrySet().forEach { (_, entry) ->
                val saved = entry.asJsonObject.get("result")
                if (saved?.isJsonObject == true && upgradeDemoResponse(saved.asJsonObject)) upgraded = true
            }
            if (upgraded) save(data)
            return data
        }
        val initial = when (scenario) {
            "showcase" -> readAsset("comparison-six.json").asJsonArray.map { it.asJsonObject }
            "seeded" -> readAsset("comparison-six.json").asJsonArray.take(5).map { it.asJsonObject }
            "negative" -> listOf(readAsset("negative-total.json").asJsonObject)
            else -> emptyList()
        }
        val listings = readAsset("import-snapshots.json").asJsonArray.map { it.asJsonObject }
            .associateBy { it.text("listing_id") }
        initial.forEach {
            val original = it.getAsJsonObject("listing")
            listings[original.text("listing_id")]?.let { current -> it.add("listing", current.deepCopy()) }
            decorateDemo(it)
            projectDemo(it)
        }
        return jsonObject(mapOf("cars" to initial, "replay" to emptyMap<String, Any?>(), "plans" to emptyMap<String, Any?>()))
            .also { save(it) }
    }

    private fun readAsset(name: String) = assets.open(name).bufferedReader().use { JsonParser.parseReader(it) }
    private suspend fun save(data: JsonObject) = snapshots.save(NextSnapshot(scope, data.toString()))
    private fun toCar(value: JsonObject) = NextJson.car(NextJson.record(value.toString()))
    private suspend fun <T> locked(block: suspend () -> T): T = withContext(Dispatchers.IO) { mutex.withLock { block() } }

    private fun normalizeListing(value: String?): String {
        val uri = runCatching { URI(value.orEmpty()) }.getOrNull()
        if (uri == null || uri.scheme !in listOf("http", "https") || uri.rawUserInfo != null || uri.port != -1) {
            throw demoError("invalid_url", "Укажите корректную ссылку на объявление.", 400)
        }
        if (uri.host != "auto.drom.ru") throw demoError("unsupported_source", "Укажите ссылку на объявление Дрома.", 400)
        if (!uri.path.orEmpty().startsWith("/demo/")) {
            throw demoError("unsupported_source", "Импорт реальных объявлений недоступен в демонстрационном режиме.", 400)
        }
        val id = Regex("^/demo/([1-9][0-9]{0,11})\\.html$").find(uri.path.orEmpty())?.groupValues?.get(1)
            ?: throw demoError("invalid_url", "Укажите корректную ссылку на объявление.", 400)
        return readAsset("demo-aliases.json").asJsonObject.get(id)?.asString ?: id
    }

    private companion object { const val ReplayWindow = 86_400_000L }
}
