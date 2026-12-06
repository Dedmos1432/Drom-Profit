import type { Car, Part, Schema } from '@/entities/comparison/contract';

export const partNames: Record<Part['part_id'], string> = {
  'front-bumper': 'Передний бампер',
  hood: 'Капот',
  'front-left-fender': 'Переднее левое крыло',
  'front-right-fender': 'Переднее правое крыло',
  'rear-left-door': 'Задняя левая дверь',
  'front-right-door': 'Передняя правая дверь',
  'rear-right-door': 'Задняя правая дверь',
  'rear-left-fender': 'Заднее левое крыло',
  'rear-right-fender': 'Заднее правое крыло',
  roof: 'Крыша',
  'trunk-lid': 'Крышка багажника',
  'rear-bumper': 'Задний бампер',
  'front-left-door': 'Передняя левая дверь',
};

const automaticTitles = {
  sunroof: 'Наличие люка',
  accidents_clear: 'ДТП не обнаружены',
  legal_clear: 'Юридические риски не обнаружены',
  usage_clear: 'Негативные особенности эксплуатации не выявлены',
  body_clear: 'Кузов без замечаний',
  technical_clear: 'Техническое состояние без замечаний',
} satisfies Record<NonNullable<Schema['Benefit']['source_key']>, string>;

function stableOrder<T extends { id: string }>(before: T[], after: T[]) {
  const order = new Map(before.map((value, index) => [value.id, index]));
  return after.sort(
    (a, b) => (order.get(a.id) ?? before.length) - (order.get(b.id) ?? before.length),
  );
}

export function project(car: Car) {
  const { overrides, listing, body_parts, defects, accidents, notes, legal, usage } = car;
  car.effective_characteristics = { ...listing.characteristics };
  Object.assign(
    car.effective_characteristics,
    Object.fromEntries(overrides.map((v) => [v.field, v.value])),
  );

  const count = (predicate: (part: Part) => boolean) => body_parts.filter(predicate).length;
  const normal = count((p) => p.status === 'original' && !p.repair_required);
  car.body_summary = {
    all_clear: normal === 13,
    checked_count: count((p) => p.status !== 'unchecked'),
    normal_count: normal,
    painted_count: count((p) => p.status === 'painted'),
    replaced_count: count((p) => p.status === 'replaced'),
    repair_count: count((p) => p.repair_required),
  };

  const previousExpenses = car.expenses;
  const previousBenefits = car.benefits;
  car.expenses = previousExpenses.filter((item) => item.origin === 'manual');
  const expense = (
    source: Pick<
      Schema['Expense'],
      'title' | 'origin' | 'technical_defect_id' | 'body_part_id' | 'source_comment'
    >,
  ) => {
    const saved = previousExpenses.find(
      (value) =>
        value.origin === source.origin &&
        value.technical_defect_id === source.technical_defect_id &&
        value.body_part_id === source.body_part_id,
    );
    car.expenses.push({
      id: saved?.id ?? crypto.randomUUID(),
      amount: saved?.amount ?? null,
      included: saved?.included ?? true,
      ...source,
    });
  };
  for (const defect of defects) {
    expense({
      origin: 'technical_defect',
      technical_defect_id: defect.id,
      body_part_id: null,
      title: defect.title,
      source_comment: defect.comment,
    });
  }
  for (const part of body_parts.filter((p) => p.repair_required)) {
    const saved = previousExpenses.find((item) => item.body_part_id === part.part_id);
    expense({
      origin: 'body_repair',
      technical_defect_id: null,
      body_part_id: part.part_id,
      title: saved?.title ?? 'Ремонт: ' + partNames[part.part_id],
      source_comment: part.comment,
    });
  }
  const sources = {
    sunroof: car.effective_characteristics.sunroof === 'yes',
    accidents_clear: car.accident_status === 'clear',
    legal_clear: legal.status === 'clear',
    usage_clear: usage.status === 'clear',
    body_clear: car.body_summary.all_clear,
    technical_clear: car.technical_status === 'clear',
  };
  car.benefits = previousBenefits.filter((item) => item.origin === 'manual');
  for (const source of Object.keys(sources) as (keyof typeof sources)[]) {
    if (!sources[source]) continue;
    const saved = previousBenefits.find((value) => value.source_key === source);
    car.benefits.push(
      saved ?? {
        id: crypto.randomUUID(),
        amount: null,
        included: true,
        source_key: source,
        title: automaticTitles[source],
        origin: 'automatic',
      },
    );
  }
  car.expenses = stableOrder(previousExpenses, car.expenses);
  car.benefits = stableOrder(previousBenefits, car.benefits);

  car.economy = mockEconomy(car);
  car.negotiation.seller_discount =
    car.negotiation.negotiated_price === null
      ? null
      : listing.price - car.negotiation.negotiated_price;
  car.has_user_records = !!(
    overrides.length ||
    defects.length ||
    accidents.length ||
    notes.length ||
    legal.status !== 'unchecked' ||
    usage.status !== 'unchecked' ||
    normal ||
    car.body_summary.checked_count ||
    car.accident_status !== 'unchecked' ||
    car.technical_status !== 'unchecked' ||
    car.expenses.length ||
    car.benefits.length ||
    car.negotiation.negotiated_price !== null
  );
  return sum(car.expenses) <= 1e12 && sum(car.benefits) <= 1e12;
}

function sum(items: { amount: number | null }[]) {
  return items.reduce((total, item) => total + (item.amount ?? 0), 0);
}

export function mockEconomy({
  listing,
  expenses,
  benefits,
  negotiation,
}: Omit<Car, 'economy'>): Car['economy'] {
  const includedExpenses = expenses.filter((item) => item.included);
  const includedBenefits = benefits.filter((item) => item.included);
  const expenseTotal = sum(includedExpenses);
  const benefitTotal = sum(includedBenefits);
  const purchasePrice = negotiation.negotiated_price ?? listing.price;
  const targetPrice = listing.price - expenseTotal + benefitTotal;
  const unpriced = includedExpenses.filter((item) => item.amount === null).length;

  return {
    listing_price: listing.price,
    purchase_price: purchasePrice,
    expenses_total: expenseTotal,
    acquisition_cost: purchasePrice + expenseTotal,
    benefits_total: benefitTotal,
    comparison_total: purchasePrice + expenseTotal - benefitTotal,
    target_purchase_price: targetPrice,
    target_price_gap: purchasePrice - targetPrice,
    is_provisional: unpriced > 0,
    unpriced_expense_count: unpriced,
    included_expense_count: includedExpenses.length,
    included_benefit_count: includedBenefits.length,
    expense_count: expenses.length,
    benefit_count: benefits.length,
    green_tag_amount: benefitTotal,
    red_tag_amount: expenseTotal,
  };
}

export function losses(before: Car, after: Car | undefined, route: string) {
  const items: Schema['LossItem'][] = [];
  const add = (kind: Schema['LossItem']['kind'], key: string, title: string) =>
    items.push({ kind, key, title, amount: null, included: null });
  if (!after) {
    add('car', before.id, before.listing.brand + ' ' + before.listing.model);
    return items;
  }
  const statusChanged = route.endsWith('-status');
  if (statusChanged) {
    for (const record of before.accidents) {
      if (!after.accidents.some((item) => item.id === record.id))
        add('accident', record.id, record.date_or_period ?? 'ДТП');
    }
    for (const record of before.defects) {
      if (!after.defects.some((item) => item.id === record.id))
        add('defect', record.id, record.title);
    }
    if (before.accident_status === 'clear' && after.accident_status === 'unchecked')
      add('inspection', 'accidents', 'Результат проверки ДТП');
    if (before.technical_status === 'clear' && after.technical_status === 'unchecked')
      add('inspection', 'technical', 'Результат технической проверки');
  }
  for (const kind of ['legal', 'usage'] as const) {
    if (before[kind].status === after[kind].status) continue;
    for (const category of before[kind].categories) {
      add(
        kind === 'legal' ? 'legal_category' : 'usage_category',
        category,
        categoryLabels[category],
      );
    }
    if (after[kind].status === 'unchecked' && before[kind].status !== 'unchecked') {
      add('inspection', kind, kind === 'legal' ? 'Юридическая проверка' : 'История эксплуатации');
    }
  }
  const expenses = before.expenses.filter(
    (item) =>
      item.origin !== 'manual' &&
      !after.expenses.some((value) => value.id === item.id) &&
      (item.amount !== null || statusChanged),
  );
  for (const item of expenses)
    items.push({
      kind: 'expense',
      key: item.id,
      title: item.title,
      amount: item.amount,
      included: item.included,
    });
  const benefits = before.benefits.filter(
    (item) =>
      item.origin === 'automatic' &&
      item.included &&
      item.amount !== null &&
      item.amount > 0 &&
      !after.benefits.some((value) => value.id === item.id),
  );
  for (const item of benefits)
    items.push({
      kind: 'benefit',
      key: item.id,
      title: item.title,
      amount: item.amount,
      included: item.included,
    });
  return items;
}

const categoryLabels = {
  registration_restrictions: 'Ограничения на регистрационные действия',
  pledge: 'Наличие залога',
  arrest: 'Арест имущества',
  wanted: 'Нахождение в розыске',
  document_issues: 'Проблемы с документами',
  other: 'Другое',
  taxi: 'Использование в такси',
  carsharing: 'Использование в каршеринге',
  commercial: 'Коммерческая эксплуатация',
  driving_school: 'Эксплуатация в автошколе',
};
