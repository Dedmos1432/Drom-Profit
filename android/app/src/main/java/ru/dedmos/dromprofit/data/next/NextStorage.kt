package ru.dedmos.dromprofit.data.next

import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.RoomDatabase
import com.google.gson.Gson
import com.google.gson.JsonElement
import com.google.gson.JsonParser
import ru.dedmos.dromprofit.domain.next.CarDetail
import java.math.BigDecimal

@Entity(tableName = "comparison_snapshots")
internal data class NextSnapshot(@PrimaryKey val scope: String, val payload: String)

@Dao
internal interface NextSnapshotDao {
    @Query("SELECT payload FROM comparison_snapshots WHERE scope = :scope")
    suspend fun read(scope: String): String?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun save(snapshot: NextSnapshot)

    @Query("DELETE FROM comparison_snapshots WHERE scope = :scope")
    suspend fun clear(scope: String)
}

@Database(entities = [NextSnapshot::class], version = 1, exportSchema = false)
internal abstract class NextDatabase : RoomDatabase() {
    abstract fun snapshots(): NextSnapshotDao
}

internal object NextJson {
    private val gson = Gson().newBuilder().serializeNulls().create()
    fun encode(value: Any?): String = gson.toJson(value)
    fun parse(text: String): Any? = value(JsonParser.parseString(text))
    fun record(text: String): Map<String, Any?> = objectValue(parse(text))
    fun cars(text: String): List<CarDetail> = (parse(text) as List<*>).map { car(objectValue(it)) }
    fun car(fields: Map<String, Any?>): CarDetail = CarDetail(fields).also {
        require(it.id.isNotBlank() && it.revision > 0)
        require(it.listing.fields.isNotEmpty() && it.economy.fields.isNotEmpty())
    }

    @Suppress("UNCHECKED_CAST")
    fun objectValue(value: Any?): Map<String, Any?> = value as? Map<String, Any?>
        ?: throw IllegalArgumentException("Expected JSON object")

    private fun value(element: JsonElement): Any? = when {
        element.isJsonNull -> null
        element.isJsonObject -> element.asJsonObject.entrySet().associate {
            if (it.key in IntegerFields && !it.value.isJsonNull) {
                require(it.value.isJsonPrimitive && it.value.asJsonPrimitive.isNumber)
                require(Regex("-?(0|[1-9][0-9]*)").matches(it.value.asString))
                require(it.value.asString.toLongOrNull() != null)
            }
            it.key to value(it.value)
        }
        element.isJsonArray -> element.asJsonArray.map(::value)
        element.asJsonPrimitive.isBoolean -> element.asBoolean
        element.asJsonPrimitive.isString -> element.asString
        else -> element.asString.toLongOrNull() ?: BigDecimal(element.asString)
    }

    private val IntegerFields = setOf(
        "revision", "current_revision", "price", "market_valuation", "amount", "estimated_work_amount", "listing_price",
        "negotiated_price", "seller_discount", "purchase_price", "target_purchase_price", "target_price_gap",
        "expenses_total", "acquisition_cost", "benefits_total", "comparison_total",
        "unpriced_expense_count", "included_expense_count", "included_benefit_count", "expense_count", "benefit_count",
        "green_tag_amount", "red_tag_amount", "before_total", "after_total", "year", "mileage_km", "owner_count", "power_hp",
    )
}
