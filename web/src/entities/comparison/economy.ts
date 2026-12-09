import type { Car } from './contract';
import { plural, rubles } from './presentation';

export function unpricedExpenses(count: number) {
  return `${count} ${plural(count, 'расход', 'расхода', 'расходов')} без суммы`;
}

export function targetLabel(provisional: boolean) {
  return provisional ? 'Предварительный ориентир для торга' : 'Ориентир для торга';
}

export function offerAssessment(car: Car) {
  const { target_purchase_price: target, target_price_gap: gap } = car.economy;
  if (target <= 0) return { gap: null, direction: 'Нет положительного ориентира для торга' };
  const direction =
    gap > 0
      ? 'выше ориентира для торга'
      : gap < 0
        ? 'ниже ориентира для торга'
        : 'совпадает с ориентиром для торга';
  return {
    gap,
    direction:
      car.negotiation.negotiated_price === null
        ? `Цена объявления ${direction}`
        : direction[0]!.toUpperCase() + direction.slice(1),
  };
}

export function signedRubles(value: number) {
  return (value > 0 ? '+' : value < 0 ? '−' : '') + rubles(Math.abs(value));
}
