package ru.dedmos.dromprofit.presentation.screens.next.records

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.WriteCommand
import ru.dedmos.dromprofit.presentation.ui.theme.ActionBackground
import ru.dedmos.dromprofit.presentation.ui.theme.ActionText
import ru.dedmos.dromprofit.presentation.ui.theme.ErrorText
import ru.dedmos.dromprofit.presentation.ui.theme.SuccessText
import ru.dedmos.dromprofit.presentation.ui.theme.WarningBackground
import ru.dedmos.dromprofit.presentation.ui.theme.WarningText
import kotlin.math.abs

@Composable
internal fun PriceAndNegotiation(
    car: CarDetail,
    version: Int,
    pending: Boolean,
    onSave: (WriteCommand) -> Unit,
    onDirty: (Boolean) -> Unit,
    onMove: (String) -> Unit,
) {
    val prices = car.negotiationPrices()
    val baseline by rememberSaveable(car.id, version) { mutableStateOf(prices.agreedPrice?.toString().orEmpty()) }
    var draft by rememberSaveable(car.id, version) { mutableStateOf(baseline) }
    var validation by rememberSaveable(car.id, version) { mutableStateOf<String?>(null) }
    val focus = LocalFocusManager.current
    val listing = prices.listingPrice
    val draftPrice = readNegotiatedPrice(draft)
    val validDraft = draftPrice?.takeIf { listing != null && it in 1..listing }
    val dirty = draft != baseline
    val canSave = dirty && draft.isNotBlank() && listing != null && !pending
    val preview = validDraft.takeIf { dirty }
    val comparisonPrice = preview ?: prices.agreedPrice ?: listing

    SideEffect { onDirty(dirty) }

    fun save() {
        if (!canSave) return
        val result = runCatching {
            requireNotNull(draftPrice) { "Укажите цену в целых рублях." }
            car.negotiatedPriceCommand(draftPrice)
        }
        result.onSuccess {
            focus.clearFocus()
            onSave(it)
        }.onFailure { validation = it.message }
    }

    Surface(
        color = ActionBackground,
        contentColor = ActionText,
        shape = MaterialTheme.shapes.large,
    ) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                "Целевая цена покупки",
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.semantics { heading() },
            )
            val target = prices.targetPrice
            when {
                target == null -> Text("Нет данных", style = MaterialTheme.typography.bodyLarge)
                target <= 0L -> Text("Нет положительной целевой цены", style = MaterialTheme.typography.bodyLarge)
                else -> Text(nextMoney(target), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            }
            if (prices.unpricedExpenses > 0L) {
                Text("Предварительная оценка", style = MaterialTheme.typography.labelLarge)
            }
            prices.differenceAt(comparisonPrice)?.let { difference ->
                val basis = when {
                    preview != null -> "По введённой цене"
                    prices.agreedPrice != null -> "По цене после переговоров"
                    else -> "По цене объявления"
                }
                HorizontalDivider(Modifier.padding(top = 4.dp), color = ActionText.copy(alpha = 0.2f))
                Text(basis, style = MaterialTheme.typography.bodySmall)
                Text(
                    if (difference == 0L) differenceLabel(difference)
                    else "${nextMoney(abs(difference))} ${differenceLabel(difference).replaceFirstChar(Char::lowercase)}",
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }

    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Результат переговоров", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                listing?.let { "Цена объявления · ${nextMoney(it)}" } ?: "Цена объявления недоступна",
                style = MaterialTheme.typography.bodyMedium,
            )
            OutlinedTextField(
                value = draft,
                onValueChange = {
                    if (it.length <= 32) {
                        draft = it
                        validation = null
                    }
                },
                label = { Text("Цена после переговоров, ₽") },
                enabled = !pending && listing != null,
                singleLine = true,
                isError = validation != null,
                supportingText = validation?.let { error -> { Text(error) } },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { save() }),
                modifier = Modifier.fillMaxWidth(),
            )
            val discount = if (listing != null && comparisonPrice != null) listing - comparisonPrice else 0L
            if (discount > 0L) {
                Text("Скидка продавца · ${nextMoney(discount)}", color = SuccessText, style = MaterialTheme.typography.bodyMedium)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = {
                        draft = baseline
                        validation = null
                        focus.clearFocus()
                    },
                    enabled = dirty && !pending,
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) { Text("Отмена") }
                Button(
                    onClick = ::save,
                    enabled = canSave,
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) { Text("Сохранить") }
            }
            if (prices.agreedPrice != null && listing != null) {
                TextButton(
                    onClick = {
                        focus.clearFocus()
                        onSave(car.negotiatedPriceCommand(null))
                    },
                    enabled = !pending,
                ) { Text("Удалить указанную цену", color = MaterialTheme.colorScheme.error) }
            }
        }
    }

    Text(
        "Основания для торга",
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.semantics { heading() },
    )
    if (prices.unpricedExpenses > 0L) {
        Surface(color = WarningBackground, contentColor = WarningText, shape = MaterialTheme.shapes.medium) {
            Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(expenseCountWithoutPrice(prices.unpricedExpenses), fontWeight = FontWeight.SemiBold)
                Text("Целевая цена может измениться после уточнения расходов.", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedCard(
            onClick = { onMove("expenses") },
            enabled = !pending,
            modifier = Modifier.weight(1f),
        ) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Необходимые вложения", style = MaterialTheme.typography.bodySmall)
                Text(nextMoney(car.economy.long("expenses_total")), color = ErrorText, fontWeight = FontWeight.Bold)
                Text("Открыть расходы", color = ActionText, style = MaterialTheme.typography.labelMedium)
            }
        }
        OutlinedCard(
            onClick = { onMove("benefits") },
            enabled = !pending,
            modifier = Modifier.weight(1f),
        ) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("Ценность преимуществ", style = MaterialTheme.typography.bodySmall)
                Text(nextMoney(car.economy.long("benefits_total")), color = SuccessText, fontWeight = FontWeight.Bold)
                Text("Открыть преимущества", color = ActionText, style = MaterialTheme.typography.labelMedium)
            }
        }
    }
}
