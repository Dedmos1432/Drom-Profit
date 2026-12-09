package ru.dedmos.dromprofit.presentation.screens.next.records

import ru.dedmos.dromprofit.domain.next.CarDetail
import ru.dedmos.dromprofit.domain.next.WriteCommand

internal data class NegotiationPrices(
    val listingPrice: Long?,
    val agreedPrice: Long?,
    val sellerDiscount: Long?,
    val targetPrice: Long?,
    val difference: Long?,
    val isProvisional: Boolean,
    val unpricedExpenses: Long,
) {
    fun differenceAt(price: Long?): Long? =
        if (price != null && targetPrice != null && targetPrice > 0L) price - targetPrice else null
}

internal fun CarDetail.negotiationPrices(): NegotiationPrices {
    val totals = economy
    val result = negotiation
    val target = totals.long("target_purchase_price")
    return NegotiationPrices(
        listingPrice = totals.long("listing_price"),
        agreedPrice = result.long("negotiated_price"),
        sellerDiscount = result.long("seller_discount"),
        targetPrice = target,
        difference = totals.long("target_price_gap").takeIf { target != null && target > 0L },
        isProvisional = totals.flag("is_provisional"),
        unpricedExpenses = totals.long("unpriced_expense_count") ?: 0L,
    )
}

internal fun readNegotiatedPrice(input: String): Long? {
    val digits = input.filterNot(Char::isWhitespace)
    return digits.takeIf { it.all { digit -> digit in '0'..'9' } }?.toLongOrNull()
}

internal fun CarDetail.negotiatedPriceCommand(price: Long?): WriteCommand {
    val path = "api/cars/$id/negotiation"
    if (price == null) return WriteCommand("DELETE", path, carId = id)
    val listingPrice = requireNotNull(economy.long("listing_price")) { "Цена объявления недоступна." }
    require(price in 1..listingPrice) { "Укажите цену от 1 до ${nextMoney(listingPrice)}." }
    return WriteCommand("PUT", path, mapOf("negotiated_price" to price), id)
}

internal fun differenceLabel(difference: Long): String = when {
    difference > 0 -> "Выше ориентира для торга"
    difference < 0 -> "Ниже ориентира для торга"
    else -> "Совпадает с ориентиром для торга"
}

internal fun expenseCountWithoutPrice(count: Long): String = when {
    count % 100 in 11..14 -> "$count расходов без суммы"
    count % 10 == 1L -> "$count расход без суммы"
    count % 10 in 2..4 -> "$count расхода без суммы"
    else -> "$count расходов без суммы"
}
