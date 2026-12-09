package ru.dedmos.dromprofit.data.next.api

import com.google.gson.*
import com.google.gson.annotations.SerializedName
import com.google.gson.reflect.TypeToken
import com.google.gson.stream.JsonReader
import com.google.gson.stream.JsonToken
import com.google.gson.stream.JsonWriter
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.ResponseBody
import retrofit2.Converter
import retrofit2.Retrofit
import java.lang.reflect.ParameterizedType
import java.lang.reflect.Type
import java.math.BigDecimal
import java.io.StringReader

@Target(AnnotationTarget.CLASS)
@Retention(AnnotationRetention.RUNTIME)
internal annotation class ApiObject(val schema: String)

@Target(AnnotationTarget.FIELD)
@Retention(AnnotationRetention.RUNTIME)
internal annotation class ApiField(
    val required: Boolean,
    val nullable: Boolean,
    val kind: String,
    val minimum: String = "",
    val maximum: String = "",
    val minLength: Int = 0,
    val maxLength: Int = Int.MAX_VALUE,
    val minItems: Int = 0,
    val maxItems: Int = Int.MAX_VALUE,
    val maxScale: Int = Int.MAX_VALUE,
    val pattern: String = "",
    val exclusiveMinimum: Boolean = false,
    val allowed: Array<String> = [],
)

internal class ApiRequestException(cause: Exception) : IllegalArgumentException("Проверьте заполненные поля.", cause)

/** The generated field rules guard Gson's coercion and its handling of missing Kotlin properties. */
private object ApiModelAdapter : TypeAdapterFactory {
    override fun <T> create(gson: Gson, type: TypeToken<T>): TypeAdapter<T>? {
        if (!type.rawType.isAnnotationPresent(ApiObject::class.java)) return null
        val delegate = gson.getDelegateAdapter(this, type)
        val fields = type.rawType.declaredFields.filter { it.isAnnotationPresent(ApiField::class.java) }
        return object : TypeAdapter<T>() {
            override fun read(reader: JsonReader): T {
                val value = JsonParser.parseReader(reader)
                require(value.isJsonObject) { "Expected an API object" }
                val obj = value.asJsonObject
                require(obj.keySet().all { key -> fields.any { it.name == key } }) { "Unknown API field" }
                for (field in fields) {
                    val rule = requireNotNull(field.getAnnotation(ApiField::class.java))
                    if (!obj.has(field.name)) {
                        require(!rule.required) { "Missing API field ${field.name}" }
                        continue
                    }
                    val item = obj.get(field.name)
                    validateField(item, rule)
                    if (!item.isJsonNull) validateType(item, field.genericType)
                }
                if (type.rawType == BodyPartInputDto::class.java) {
                    require(obj.has("work_kind") || obj.has("repair_required")) { "Missing API work kind" }
                }
                if (type.rawType == OverrideDto::class.java) {
                    validateOverride(obj.get("field").asString, obj.get("value"))
                }
                return requireNotNull(delegate.fromJsonTree(obj))
            }

            override fun write(writer: JsonWriter, value: T) = delegate.write(writer, value)
        }
    }

    private fun validateField(value: JsonElement, rule: ApiField) {
        if (value.isJsonNull) {
            require(rule.nullable) { "Null is not allowed" }
            return
        }
        when (rule.kind) {
            "integer", "number" -> {
                require(value.isJsonPrimitive && value.asJsonPrimitive.isNumber)
                if (rule.kind == "integer") {
                    require(Regex("-?(0|[1-9][0-9]*)").matches(value.asString) && value.asString.toLongOrNull() != null)
                }
                val number = value.asBigDecimal
                if (rule.minimum.isNotEmpty()) {
                    val min = BigDecimal(rule.minimum)
                    require(if (rule.exclusiveMinimum) number > min else number >= min)
                }
                if (rule.maximum.isNotEmpty()) require(number <= BigDecimal(rule.maximum))
                require(number.stripTrailingZeros().scale() <= rule.maxScale)
            }
            "string" -> {
                require(value.isJsonPrimitive && value.asJsonPrimitive.isString)
                val text = value.asString
                require(text.codePointCount(0, text.length) in rule.minLength..rule.maxLength)
                if (rule.pattern.isNotEmpty()) require(Regex(rule.pattern).containsMatchIn(text))
                if (rule.allowed.isNotEmpty()) require(text in rule.allowed)
            }
            "array" -> require(value.isJsonArray && value.asJsonArray.size() in rule.minItems..rule.maxItems)
            "boolean" -> require(value.isJsonPrimitive && value.asJsonPrimitive.isBoolean)
            "object" -> require(value.isJsonObject)
            "scalar" -> require(value.isJsonPrimitive && (value.asJsonPrimitive.isString || value.asJsonPrimitive.isNumber))
            else -> error("Unsupported API field kind")
        }
    }

    fun validateOverride(field: String, value: JsonElement) {
        validateField(value, requireNotNull(apiOverrideRules[field]))
    }

    private fun validateType(value: JsonElement, type: Type) {
        if (type is ParameterizedType && type.rawType == List::class.java) {
            require(value.isJsonArray)
            value.asJsonArray.forEach { validateType(it, type.actualTypeArguments.single()) }
        } else if (type is Class<*>) {
            when {
                type.isEnum -> {
                    require(value.isJsonPrimitive && value.asJsonPrimitive.isString)
                    require(requireNotNull(type.enumConstants).any {
                        type.getField((it as Enum<*>).name).getAnnotation(SerializedName::class.java)?.value == value.asString
                    }) { "Unknown API enum" }
                }
                type == String::class.java -> require(value.isJsonPrimitive && value.asJsonPrimitive.isString)
                type.isAnnotationPresent(ApiObject::class.java) -> require(value.isJsonObject)
            }
        }
    }
}

internal object ApiJson {
    private val gson = GsonBuilder().serializeNulls().setStrictness(Strictness.STRICT)
        .registerTypeAdapterFactory(ApiModelAdapter).create()

    fun encode(value: Any?): String = gson.toJson(value)
    fun tree(value: Any?): JsonElement = gson.toJsonTree(value)
    fun validateOverride(field: String, value: Any?) = ApiModelAdapter.validateOverride(field, tree(value))
    fun <T> read(text: String, type: Class<T>): T = requireNotNull(type.cast(read(text, type as Type)))

    fun <T> request(body: Map<String, Any?>?, type: Class<T>): T = try {
        read(encode(body), type)
    } catch (error: Exception) {
        throw ApiRequestException(error)
    }

    fun command(body: Map<String, Any?>?, type: Class<*>): RequestBody = try {
        val json = encode(body)
        read(json, type)
        // Round-tripping through a nullable DTO would turn omitted keys into explicit nulls.
        json.toRequestBody("application/json; charset=utf-8".toMediaType())
    } catch (error: Exception) {
        throw ApiRequestException(error)
    }

    private fun read(text: String, type: Type): Any = gson.newJsonReader(StringReader(text)).use { reader ->
        val result = requireNotNull(gson.fromJson<Any>(reader, type))
        require(reader.peek() == JsonToken.END_DOCUMENT) { "Trailing JSON content" }
        result
    }

    val converter = object : Converter.Factory() {
        override fun responseBodyConverter(type: Type, annotations: Array<Annotation>, retrofit: Retrofit): Converter<ResponseBody, *>? {
            if (!supports(type)) return null
            return Converter<ResponseBody, Any> { body -> body.use { read(it.string(), type) } }
        }

        override fun requestBodyConverter(
            type: Type, parameterAnnotations: Array<Annotation>, methodAnnotations: Array<Annotation>, retrofit: Retrofit,
        ): Converter<*, RequestBody>? {
            if (!supports(type)) return null
            return Converter<Any, RequestBody> {
                // Also validate constructed DTOs before sending a request.
                read(encode(it), type)
                encode(it).toRequestBody("application/json; charset=utf-8".toMediaType())
            }
        }

        private fun supports(type: Type): Boolean = when (type) {
            is ParameterizedType -> type.rawType == List::class.java && supports(type.actualTypeArguments.single())
            is Class<*> -> type.isAnnotationPresent(ApiObject::class.java)
            else -> false
        }
    }
}
