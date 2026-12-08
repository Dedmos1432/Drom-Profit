package ru.dedmos.dromprofit.data.next.api

internal data class ApiOperation(
    val id: String,
    val method: String,
    val path: String,
    val status: Int,
    val bodyType: Class<*>?,
) {
    val isCarWrite: Boolean get() = method != "GET" && path.startsWith("api/cars/")

    fun arguments(actualPath: String): Map<String, String> {
        val actual = actualPath.trimStart('/').split('/')
        val template = path.split('/')
        require(actual.size == template.size)
        return template.zip(actual).mapNotNull { (segment, value) ->
            if (!segment.startsWith('{')) {
                require(value == segment)
                null
            } else {
                require(Regex("[a-zA-Z0-9_-]+").matches(value))
                segment.removeSurrounding("{", "}") to value
            }
        }.toMap()
    }
}
