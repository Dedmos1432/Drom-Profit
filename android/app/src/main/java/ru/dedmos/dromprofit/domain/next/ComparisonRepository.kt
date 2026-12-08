package ru.dedmos.dromprofit.domain.next

import kotlinx.coroutines.flow.StateFlow
import java.util.UUID
import java.math.BigDecimal

data class RecordData(val fields: Map<String, Any?> = emptyMap()) {
    operator fun get(key: String): Any? = fields[key]
    fun value(key: String): Any? = fields[key]
    fun text(key: String): String? = fields[key] as? String
    fun number(key: String): Number? = fields[key] as? Number
    fun long(key: String): Long? = number(key)?.let {
        if (it is BigDecimal) runCatching { it.longValueExact() }.getOrNull() else it.toLong()
    }
    fun flag(key: String): Boolean = fields[key] == true
    fun record(key: String): RecordData = RecordData(fields[key].asRecord())
    fun records(key: String): List<RecordData> = (fields[key] as? List<*>)
        .orEmpty().map { RecordData(it.asRecord()) }
    fun strings(key: String): List<String> = (fields[key] as? List<*>)
        .orEmpty().filterIsInstance<String>()
}

@Suppress("UNCHECKED_CAST")
private fun Any?.asRecord(): Map<String, Any?> = this as? Map<String, Any?> ?: emptyMap()

data class CarDetail(val fields: Map<String, Any?>) {
    private val data get() = RecordData(fields)
    val id get() = requireNotNull(data.text("id"))
    val revision get() = requireNotNull(data.long("revision"))
    val listing get() = data.record("listing")
    val characteristics get() = data.record("effective_characteristics")
    val overrides get() = data.records("overrides")
    val accidents get() = data.records("accidents")
    val defects get() = data.records("defects")
    val bodyParts get() = data.records("body_parts")
    val expenses get() = data.records("expenses")
    val benefits get() = data.records("benefits")
    val notes get() = data.records("notes")
    val legal get() = data.record("legal")
    val usage get() = data.record("usage")
    val bodySummary get() = data.record("body_summary")
    val economy get() = data.record("economy")
    val negotiation get() = data.record("negotiation")
    val reportUrl get() = data.text("report_url")
    val accidentStatus get() = data.text("accident_status") ?: "unchecked"
    val technicalStatus get() = data.text("technical_status") ?: "unchecked"
    val hasUserRecords get() = data.flag("has_user_records")
}

data class WriteCommand(
    val method: String,
    val path: String,
    val body: Map<String, Any?>? = null,
    val carId: String? = null,
)

data class WriteAttempt(
    val command: WriteCommand,
    val key: String = UUID.randomUUID().toString(),
    val revision: Long? = null,
    val confirmationToken: String? = null,
    val startedAt: Long = System.currentTimeMillis(),
)

data class ConfirmationPlan(
    val revision: Long,
    val items: List<RecordData>,
    val beforeTotal: Long,
    val afterTotal: Long?,
    val token: String,
    val expiresAt: String,
)

class ComparisonApiException(
    val code: String,
    override val message: String,
    val status: Int? = null,
    val confirmation: ConfirmationPlan? = null,
    val retryAfter: Int? = null,
    val uncertain: Boolean = false,
    val fieldErrors: List<RecordData> = emptyList(),
    cause: Throwable? = null,
) : Exception(message, cause)

interface ComparisonRepository {
    val isDemo: Boolean
    val requiresNewSession: StateFlow<Boolean>
    suspend fun getCars(): List<CarDetail>
    suspend fun getCar(id: String): CarDetail = getCars().single { it.id == id }
    suspend fun execute(attempt: WriteAttempt): CarDetail?
    suspend fun restartSession()
}
