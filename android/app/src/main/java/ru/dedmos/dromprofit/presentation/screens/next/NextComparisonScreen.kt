
package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.DirectionsCar
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.screens.next.records.NextCarDialog
import ru.dedmos.dromprofit.presentation.screens.next.records.carTitle
import ru.dedmos.dromprofit.presentation.ui.theme.BrandRed
import ru.dedmos.dromprofit.presentation.viewmodels.NextComparisonViewModel

private val ComparisonBackground = Color(0xFFF6F7F9)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun NextComparisonRoute(viewModel: NextComparisonViewModel = hiltViewModel()) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val sessionRejected by viewModel.requiresNewSession.collectAsStateWithLifecycle()
    val currentCar = state.cars.find { it.id == state.dialog?.carId }
    var importOpen by rememberSaveable { mutableStateOf(false) }
    var rowsOpen by rememberSaveable { mutableStateOf(false) }
    var headerExpanded by rememberSaveable { mutableStateOf(true) }
    var hiddenRows by rememberSaveable { mutableStateOf(emptyList<String>()) }
    val expansion = rememberSaveable(saver = ComparisonRowExpansion.Saver) { ComparisonRowExpansion() }
    val snackbar = remember { SnackbarHostState() }
    val busy = state.loading || state.importing || state.pending
    val canImport = !busy && !sessionRejected && (state.cars.isNotEmpty() || state.loadError == null)

    LaunchedEffect(state.importedCarId) {
        val importedId = state.importedCarId ?: return@LaunchedEffect
        importOpen = false
        snackbar.showSnackbar("Автомобиль добавлен в сравнение")
        viewModel.consumeImport(importedId)
    }
    LaunchedEffect(sessionRejected) {
        if (sessionRejected) {
            importOpen = false
            rowsOpen = false
        }
    }

    Scaffold(
        containerColor = ComparisonBackground,
        snackbarHost = { SnackbarHost(snackbar) },
        topBar = {
            TopAppBar(
                title = {
                    Text(
                        buildAnnotatedString {
                            withStyle(SpanStyle(color = BrandRed)) { append("Дром") }
                            append(" Профит")
                        },
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                    )
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
                actions = {
                    IconButton(
                        onClick = { rowsOpen = true },
                        enabled = state.cars.isNotEmpty() && !sessionRejected,
                    ) {
                        Icon(Icons.Outlined.Tune, contentDescription = "Строки сравнения")
                    }
                    IconButton(onClick = viewModel::refresh, enabled = !busy && !sessionRejected) {
                        Icon(Icons.Outlined.Refresh, contentDescription = "Обновить сравнение")
                    }
                },
            )
        },
    ) { insets ->
        Box(
            Modifier.fillMaxSize().padding(insets).consumeWindowInsets(insets),
            contentAlignment = Alignment.TopCenter,
        ) {
            Column(
                Modifier.widthIn(max = 1200.dp).fillMaxSize().padding(horizontal = 12.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                ComparisonHeading(
                    count = state.cars.size,
                    demo = viewModel.isDemo,
                    canImport = canImport,
                    onAdd = { importOpen = true },
                    modifier = Modifier.padding(top = 12.dp),
                )
                if (state.loading && state.cars.isNotEmpty()) {
                    LinearProgressIndicator(Modifier.fillMaxWidth())
                }
                state.loadError?.let { message ->
                    OutlinedCard(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp)) {
                            Text(message, color = MaterialTheme.colorScheme.error)
                            TextButton(onClick = viewModel::refresh) { Text("Повторить") }
                        }
                    }
                }
                when {
                    state.cars.isNotEmpty() -> NextComparisonTable(
                        cars = state.cars,
                        importedCarId = state.importedCarId,
                        modifier = Modifier.weight(1f).padding(bottom = 8.dp),
                        headerExpanded = headerExpanded,
                        hiddenRows = hiddenRows,
                        expansion = expansion,
                        onToggleHeader = { headerExpanded = !headerExpanded },
                        onShowRows = { rowsOpen = true },
                        open = viewModel::open,
                    )
                    state.loading -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator()
                    }
                    state.loadError == null -> EmptyComparison(
                        onAdd = { importOpen = true },
                        enabled = canImport,
                    )
                }
            }
        }
    }

    if (rowsOpen && !sessionRejected && state.cars.isNotEmpty()) {
        ComparisonRowsSheet(
            headerExpanded = headerExpanded,
            hiddenRows = hiddenRows,
            expansion = expansion,
            onHeaderChange = { headerExpanded = it },
            onToggleRow = { row ->
                hiddenRows = if (row.name in hiddenRows) hiddenRows - row.name else hiddenRows + row.name
            },
            onShowAll = { hiddenRows = emptyList() },
            onDismiss = { rowsOpen = false },
        )
    }
    if (importOpen && !sessionRejected) {
        NextCarImportSheet(
            url = state.url,
            importing = state.importing,
            submitEnabled = canImport && state.url.isNotBlank(),
            error = state.importError,
            onUrlChange = viewModel::setUrl,
            onSubmit = viewModel::importCar,
            onDismiss = { if (!state.importing) importOpen = false },
        )
    }
    val dialog = state.dialog
    if (!sessionRejected && currentCar != null && dialog != null) {
        if (dialog.target != "remove") {
            NextCarDialog(
                car = currentCar,
                target = dialog.target,
                pending = state.pending || state.confirmation != null,
                error = state.writeError,
                onCommand = viewModel::write,
                onClose = viewModel::close,
            )
        } else if (state.confirmation == null && state.writeError != null && !state.pending) {
            RemoveErrorDialog(currentCar, state.writeError.orEmpty(), viewModel::close) {
                viewModel.write(
                    WriteCommand("DELETE", "api/cars/${currentCar.id}", carId = currentCar.id),
                    viewModel::close,
                )
            }
        }
    }
    val plan = state.confirmation
    if (!sessionRejected && plan != null) {
        NextOperationDialog(
            plan = plan,
            car = currentCar,
            command = state.confirmationCommand,
            removingCar = dialog?.target == "remove",
            pending = state.pending,
            error = state.writeError,
            onConfirm = viewModel::confirm,
            onCancel = viewModel::cancelConfirmation,
        )
    }
    if (sessionRejected) {
        AlertDialog(
            properties = DialogProperties(dismissOnBackPress = false, dismissOnClickOutside = false),
            onDismissRequest = {},
            title = { Text("Сессия больше недоступна") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Сервер не принял сохранённую сессию. Новая сессия создаст отдельное сравнение.")
                    state.writeError?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                }
            },
            confirmButton = {
                Button(enabled = !busy, onClick = viewModel::restart) {
                    Text(if (state.pending) "Создаём…" else "Начать новую сессию")
                }
            },
        )
    }
}

@Composable
private fun ComparisonHeading(
    count: Int,
    demo: Boolean,
    canImport: Boolean,
    onAdd: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                "Сравнение",
                style = MaterialTheme.typography.headlineSmall,
                modifier = Modifier.semantics { heading() },
            )
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (count > 0) {
                    Text(
                        vehicleCount(count),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (demo) {
                    Text(
                        if (count > 0) "· Демоданные" else "Демонстрационные данные",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        if (count > 0) {
            Button(
                onClick = onAdd,
                enabled = canImport,
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Icon(Icons.Outlined.Add, contentDescription = null, modifier = Modifier.size(20.dp))
                Text("Добавить", Modifier.padding(start = 6.dp))
            }
        }
    }
}

@Composable
private fun EmptyComparison(onAdd: () -> Unit, enabled: Boolean) {
    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Surface(
                shape = MaterialTheme.shapes.large,
                color = MaterialTheme.colorScheme.primaryContainer,
            ) {
                Icon(
                    Icons.Outlined.DirectionsCar,
                    contentDescription = null,
                    modifier = Modifier.padding(14.dp).size(28.dp),
                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                )
            }
            Text("Добавьте первый автомобиль", style = MaterialTheme.typography.titleMedium)
            Text(
                "Сравнивайте автомобили по состоянию и стоимости с учётом вложений.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            Button(onClick = onAdd, enabled = enabled, modifier = Modifier.heightIn(min = 48.dp)) {
                Text("Добавить по ссылке")
            }
        }
    }
}

@Composable
private fun RemoveErrorDialog(car: CarDetail, error: String, onDismiss: () -> Unit, onRetry: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Не удалось удалить автомобиль") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(carTitle(car), fontWeight = FontWeight.SemiBold)
                Text(error, color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = { TextButton(onClick = onRetry) { Text("Повторить") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Отмена") } },
    )
}

private fun vehicleCount(count: Int): String {
    val noun = when {
        count % 100 in 11..14 -> "автомобилей"
        count % 10 == 1 -> "автомобиль"
        count % 10 in 2..4 -> "автомобиля"
        else -> "автомобилей"
    }
    return "$count $noun"
}
