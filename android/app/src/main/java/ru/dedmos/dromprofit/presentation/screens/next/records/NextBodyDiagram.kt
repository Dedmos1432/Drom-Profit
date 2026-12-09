package ru.dedmos.dromprofit.presentation.screens.next.records

import android.graphics.Paint
import android.graphics.Region
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asAndroidPath
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.w3c.dom.Element
import org.xml.sax.InputSource
import ru.dedmos.dromprofit.R
import ru.dedmos.dromprofit.domain.next.RecordData
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.min

private const val DiagramWidth = 216f
private const val DiagramHeight = 428f

private data class DiagramShape(
    val path: Path,
    val fill: Color?,
    val brush: Brush?,
    val stroke: Color?,
    val strokeWidth: Float,
    val alpha: Float,
    val partId: String?,
)

private data class BodyOutline(val id: String, val path: Path, val region: Region)
private data class BodyDrawing(val shapes: List<DiagramShape>, val outlines: List<BodyOutline>)

private fun bodyDescription(id: String, part: RecordData?): String = buildString {
    append(bodyPartNames.getValue(id))
    append(", ")
    append((part?.conditions() ?: listOf(BodyCondition.UNCHECKED)).joinToString(", ") { it.label })
    part?.number("paint_thickness_um")?.let { append(", $it мкм") }
}

/** Native rendering of the approved 13-part body geometry, shared by the table and editor. */
@Composable
fun NextBodyDiagram(
    parts: List<RecordData>,
    modifier: Modifier = Modifier,
    selected: String? = null,
    onSelect: ((String) -> Unit)? = null,
    compact: Boolean = false,
) {
    val context = LocalContext.current
    val drawing by produceState<BodyDrawing?>(null, context) {
        value = withContext(Dispatchers.IO) {
            context.resources.openRawResource(R.raw.next_body_full).use(::readBodyDrawing)
        }
    }
    val indexed = remember(parts) { parts.associateBy { it.text("part_id") } }
    val paint = remember { Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; isFakeBoldText = true } }
    val description = if (compact) Modifier.semantics {
        contentDescription = parts.filter { it.text("status") != "unchecked" }.joinToString("; ") {
            bodyDescription(requireNotNull(it.text("part_id")), it)
        }.ifEmpty { "Кузов не проверен" }
    } else Modifier
    BoxWithConstraints(modifier.then(description).size(if (compact) 56.dp else 180.dp, if (compact) 112.dp else 357.dp)) {
        val width = constraints.maxWidth.toFloat()
        val height = constraints.maxHeight.toFloat()
        val scale = min(width / DiagramWidth, height / DiagramHeight)
        val left = (width - DiagramWidth * scale) / 2f
        val top = (height - DiagramHeight * scale) / 2f
        val geometry = drawing
        Canvas(
            Modifier.fillMaxSize().pointerInput(geometry, onSelect) {
                if (onSelect != null && geometry != null) detectTapGestures { tap ->
                    val x = ((tap.x - left) / scale).toInt()
                    val y = ((tap.y - top) / scale).toInt()
                    geometry.outlines.lastOrNull { it.region.contains(x, y) }?.let { onSelect(it.id) }
                }
            },
        ) {
            if (geometry == null) return@Canvas
            withTransform({ translate(left, top); scale(scale, scale, Offset.Zero) }) {
                for (shape in geometry.shapes) {
                    val part = indexed[shape.partId]
                    val conditions = part?.conditions().orEmpty().ifEmpty { listOf(BodyCondition.UNCHECKED) }
                    val secondary = conditions.getOrNull(1)
                    shape.fill?.let { fill ->
                        if (shape.partId == null) {
                            drawPath(shape.path, fill, alpha = shape.alpha)
                        } else if (secondary == null) {
                            drawPath(shape.path, conditions.first().color)
                        } else {
                            val bounds = geometry.outlines.first { it.id == shape.partId }.path.getBounds()
                            val midpoint = bounds.center.x
                            clipRect(0f, 0f, midpoint, DiagramHeight) {
                                drawPath(shape.path, conditions.first().color)
                            }
                            clipRect(midpoint, 0f, DiagramWidth, DiagramHeight) {
                                drawPath(shape.path, secondary.color)
                            }
                        }
                    }
                    shape.brush?.let { brush ->
                        if (shape.partId == null || conditions.singleOrNull() == BodyCondition.UNCHECKED) {
                            drawPath(shape.path, brush, alpha = shape.alpha)
                        }
                    }
                    shape.stroke?.let { stroke ->
                        val partStroke = Color(0xFF596575)
                        drawPath(shape.path, if (shape.partId == null) stroke else partStroke,
                            alpha = shape.alpha, style = Stroke(if (shape.partId == null) shape.strokeWidth else 1.5f))
                    }
                }
                geometry.outlines.firstOrNull { it.id == selected }?.let {
                    drawPath(it.path, Color.White, style = Stroke(5.2f))
                    drawPath(it.path, Color(0xFF0754A8), style = Stroke(3.2f))
                }
                if (!compact && onSelect != null) {
                    for (outline in geometry.outlines) {
                        val amount = indexed[outline.id]?.number("paint_thickness_um") ?: continue
                        val anchor = paintAnchors.getValue(outline.id)
                        val text = amount.toString().removeSuffix(".0")
                        paint.textSize = 13f
                        val vertical = anchor.size > 3 && paint.measureText(text) > anchor[2]
                        val available = if (vertical) anchor[3] else anchor[2]
                        val measured = paint.measureText(text)
                        if (measured > available) paint.textSize *= available / measured
                        val canvas = drawContext.canvas.nativeCanvas
                        canvas.save()
                        if (vertical) canvas.rotate(-90f, anchor[0], anchor[1])
                        val baseline = anchor[1] - (paint.ascent() + paint.descent()) / 2
                        paint.style = Paint.Style.STROKE
                        paint.strokeWidth = 2f
                        paint.color = android.graphics.Color.WHITE
                        canvas.drawText(text, anchor[0], baseline, paint)
                        paint.style = Paint.Style.FILL
                        paint.color = android.graphics.Color.rgb(32, 38, 45)
                        canvas.drawText(text, anchor[0], baseline, paint)
                        canvas.restore()
                    }
                }
            }
        }
        if (geometry != null && onSelect != null) {
            for (outline in geometry.outlines) {
                val bounds = outline.path.getBounds()
                val part = indexed[outline.id]
                val description = bodyDescription(outline.id, part)
                val boxLeft = (left + bounds.left * scale) / width * maxWidth.value
                val boxTop = (top + bounds.top * scale) / height * maxHeight.value
                Box(
                    Modifier.offset(boxLeft.dp, boxTop.dp)
                        .size((bounds.width * scale / width * maxWidth.value).dp,
                            (bounds.height * scale / height * maxHeight.value).dp)
                        .semantics {
                            role = Role.Button
                            contentDescription = description
                            this.selected = outline.id == selected
                            onClick { onSelect(outline.id); true }
                        },
                )
            }
        }
    }
}

private fun parseColor(text: String): Color? =
    if (text.startsWith('#')) Color(android.graphics.Color.parseColor(text)) else null

private fun readBodyDrawing(input: java.io.InputStream): BodyDrawing {
    val factory = DocumentBuilderFactory.newInstance().apply {
        isNamespaceAware = true
    }
    val builder = factory.newDocumentBuilder().apply {
        setEntityResolver { _, _ -> InputSource(java.io.StringReader("")) }
    }
    val document = builder.parse(input)
    val elements = document.getElementsByTagName("*")
    val ids = buildMap {
        for (index in 0 until elements.length) {
            val element = elements.item(index) as Element
            if (element.hasAttribute("id")) put(element.getAttribute("id"), element)
        }
    }
    val shapes = mutableListOf<DiagramShape>()
    val outlines = mutableListOf<BodyOutline>()
    fun visit(element: Element, part: String? = null, inheritedAlpha: Float = 1f) {
        if (element.localName in setOf("defs", "mask", "clipPath", "text")) return
        val partId = element.getAttribute("data-part-id").takeIf(String::isNotBlank) ?: part
        val alpha = inheritedAlpha * (element.getAttribute("opacity").toFloatOrNull() ?: 1f)
        if (element.localName == "path" || element.localName == "use") {
            val target = if (element.localName == "use") {
                val href = element.getAttributeNS("http://www.w3.org/1999/xlink", "href").removePrefix("#")
                ids[href]
            } else element
            val data = target?.getAttribute("d").orEmpty()
            if (data.isNotBlank()) {
                val path = PathParser().parsePathString(data).toPath()
                val fill = element.getAttribute("fill")
                val stroke = parseColor(element.getAttribute("stroke"))
                val gradientId = fill.removePrefix("url(#").removeSuffix(")")
                val gradient = ids[gradientId]
                val brush = gradient?.let { readGradient(it, path) }
                shapes += DiagramShape(path, parseColor(fill), brush, stroke,
                    element.getAttribute("stroke-width").toFloatOrNull() ?: 1f, alpha, partId)
                if (partId != null && stroke != null) {
                    val region = Region().apply { setPath(path.asAndroidPath(), Region(0, 0, 216, 428)) }
                    outlines += BodyOutline(partId, path, region)
                }
            }
        }
        val children = element.childNodes
        for (index in 0 until children.length) (children.item(index) as? Element)?.let { visit(it, partId, alpha) }
    }
    visit(document.documentElement)
    return BodyDrawing(shapes, outlines.distinctBy(BodyOutline::id))
}

private fun readGradient(element: Element, path: Path): Brush? {
    val children = element.getElementsByTagName("stop")
    val stops = (0 until children.length).map { index ->
        val stop = children.item(index) as Element
        val offset = stop.getAttribute("offset").toFloatOrNull() ?: 0f
        val color = parseColor(stop.getAttribute("stop-color")) ?: Color.Transparent
        offset to color.copy(alpha = stop.getAttribute("stop-opacity").toFloatOrNull() ?: 1f)
    }.toTypedArray()
    if (stops.isEmpty()) return null
    fun coordinate(name: String) = element.getAttribute(name).toFloatOrNull() ?: 0f
    if (element.localName == "linearGradient") return Brush.linearGradient(
        *stops, start = Offset(coordinate("x1"), coordinate("y1")), end = Offset(coordinate("x2"), coordinate("y2")),
    )
    val bounds = path.getBounds()
    return Brush.radialGradient(*stops, center = bounds.center, radius = maxOf(bounds.width, bounds.height) / 2f)
}

private val paintAnchors = mapOf(
    "front-bumper" to floatArrayOf(108f, 27f, 86f),
    "hood" to floatArrayOf(108f, 82f, 86f),
    "front-left-fender" to floatArrayOf(30f, 103f, 23f, 74f),
    "front-right-fender" to floatArrayOf(186f, 103f, 23f, 74f),
    "front-left-door" to floatArrayOf(34f, 183f, 25f, 68f),
    "front-right-door" to floatArrayOf(182f, 183f, 25f, 68f),
    "rear-left-door" to floatArrayOf(32f, 247f, 25f, 58f),
    "rear-right-door" to floatArrayOf(184f, 247f, 25f, 58f),
    "roof" to floatArrayOf(108f, 224f, 76f),
    "rear-left-fender" to floatArrayOf(31f, 325f, 22f, 53f),
    "rear-right-fender" to floatArrayOf(185f, 325f, 22f, 53f),
    "trunk-lid" to floatArrayOf(108f, 344f, 78f),
    "rear-bumper" to floatArrayOf(108f, 396f, 84f),
)
