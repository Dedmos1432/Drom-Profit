package ru.dedmos.dromprofit.presentation.screens.next.records

import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.WriteCommand

internal data class NegotiationPrices(
    val listingPrice: Long?,
    val agreedPrice: Long?,
    val targetPrice: Long?,
    val unpricedExpenses: Long,
) {
    val difference: Long? get() = differenceAt(agreedPrice ?: listingPrice)

    fun differenceAt(price: Long?): Long? =
        if (price != null && targetPrice != null && targetPrice > 0L) price - targetPrice else null
}

internal fun CarDetail.negotiationPrices(): NegotiationPrices {
    val price = economy.long("listing_price")
    val expenses = economy.long("expenses_total")
    val benefits = economy.long("benefits_total")
    // Use only the expense and benefit totals already included by the server.
    val target = if (price != null && expenses != null && benefits != null) price - expenses + benefits else null
    return NegotiationPrices(
        listingPrice = price,
        agreedPrice = economy.long("price_after_bargain").takeIf { (economy.long("bargain") ?: 0L) > 0L },
        targetPrice = target,
        unpricedExpenses = economy.long("unpriced_expense_count") ?: 0L,
    )
}

internal fun readNegotiatedPrice(input: String): Long? {
    val digits = input.filterNot(Char::isWhitespace)
    return digits.takeIf { it.all { digit -> digit in '0'..'9' } }?.toLongOrNull()
}

internal fun CarDetail.negotiatedPriceCommand(price: Long?): WriteCommand {
    val listingPrice = requireNotNull(economy.long("listing_price")) { "Цена объявления недоступна." }
    require(price == null || price in 1..listingPrice) { "Укажите цену от 1 до ${nextMoney(listingPrice)}." }
    val discount = price?.let { listingPrice - it } ?: 0L
    return WriteCommand("PUT", "api/cars/$id/bargain", mapOf("amount" to discount), id)
}

internal fun differenceLabel(difference: Long): String = when {
    difference > 0 -> "Выше целевой цены"
    difference < 0 -> "Ниже целевой цены"
    else -> "Совпадает с целевой ценой"
}

internal fun expenseCountWithoutPrice(count: Long): String = when {
    count % 100 in 11..14 -> "$count расходов без суммы"
    count % 10 == 1L -> "$count расход без суммы"
    count % 10 in 2..4 -> "$count расхода без суммы"
    else -> "$count расходов без суммы"
}
