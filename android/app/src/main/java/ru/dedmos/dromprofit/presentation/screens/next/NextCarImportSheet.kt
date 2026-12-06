
package ru.dedmos.dromprofit.presentation.screens.next

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentPaste
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalBottomSheetProperties
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboard
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun NextCarImportSheet(
    url: String,
    importing: Boolean,
    submitEnabled: Boolean,
    error: String?,
    onUrlChange: (String) -> Unit,
    onSubmit: () -> Unit,
    onDismiss: () -> Unit,
) {
    val clipboard = LocalClipboard.current
    val focus = LocalFocusManager.current
    val scope = rememberCoroutineScope()
    var pasteMessage by remember { mutableStateOf<String?>(null) }
    val submit = {
        if (submitEnabled) {
            focus.clearFocus()
            pasteMessage = null
            onSubmit()
        }
    }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        sheetGesturesEnabled = !importing,
        properties = ModalBottomSheetProperties(
            shouldDismissOnBackPress = !importing,
            shouldDismissOnClickOutside = !importing,
        ),
        containerColor = MaterialTheme.colorScheme.surface,
    ) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(
                start = 20.dp, end = 20.dp, bottom = 20.dp,
            ),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    "Добавить автомобиль",
                    modifier = Modifier.weight(1f).semantics { heading() },
                    style = MaterialTheme.typography.titleLarge,
                )
                IconButton(onClick = onDismiss, enabled = !importing) {
                    Icon(Icons.Outlined.Close, contentDescription = "Закрыть добавление")
                }
            }
            val feedback = error ?: pasteMessage
            OutlinedTextField(
                value = url,
                onValueChange = {
                    pasteMessage = null
                    onUrlChange(it)
                },
                enabled = !importing,
                singleLine = true,
                label = { Text("Ссылка на объявление") },
                placeholder = { Text("https://auto.drom.ru/…") },
                isError = error != null,
                supportingText = feedback?.let { message -> { Text(message) } },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { submit() }),
                modifier = Modifier.fillMaxWidth(),
            )
            TextButton(
                onClick = {
                    scope.launch {
                        val clip = clipboard.getClipEntry()?.clipData
                        val item = clip?.takeIf { it.itemCount > 0 }?.getItemAt(0)
                        val value = (item?.text?.toString() ?: item?.uri?.toString())?.trim()
                        if (value.isNullOrEmpty()) {
                            pasteMessage = "В буфере обмена нет ссылки."
                        } else {
                            pasteMessage = null
                            onUrlChange(value)
                        }
                    }
                },
                enabled = !importing,
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Icon(Icons.Outlined.ContentPaste, contentDescription = null, modifier = Modifier.size(18.dp))
                Text("Вставить ссылку", Modifier.padding(start = 8.dp))
            }
            Button(
                onClick = submit,
                enabled = submitEnabled,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            ) {
                if (importing) {
                    CircularProgressIndicator(
                        Modifier.padding(end = 8.dp).size(24.dp),
                        strokeWidth = 2.dp,
                    )
                }
                Text(if (importing) "Добавляем…" else "Добавить в сравнение")
            }
        }
    }
}
