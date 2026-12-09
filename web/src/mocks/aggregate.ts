import type { Car, Command, Part, Schema } from '@/entities/comparison/contract';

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

export function project(car: Car, cmd?: Command) {
  const partEstimate = cmd?.route === '/api/cars/{car_id}/body/{part_id}' ? cmd : undefined;
  const defectEstimate = cmd?.route === '/api/cars/{car_id}/defects' ||
    (cmd?.route === '/api/cars/{car_id}/defects/{item_id}' && cmd.method === 'put')
    ? cmd : undefined;
  const defectId = defectEstimate?.method === 'put'
    ? defectEstimate.params.item_id : car.defects.at(-1)?.id;
  const { overrides, listing, body_parts, defects, accidents, notes, legal, usage } = car;
  car.effective_characteristics = { ...listing.characteristics };
  Object.assign(
    car.effective_characteristics,
    Object.fromEntries(overrides.map((v) => [v.field, v.value])),
  );

  const count = (predicate: (part: Part) => boolean) => body_parts.filter(predicate).length;
  const normal = count((p) => p.status === 'original' && !p.work_kind);
  car.body_summary = {
    all_clear: normal === 13,
    checked_count: count((p) => p.status !== 'unchecked'),
    normal_count: normal,
    painted_count: count((p) => p.status === 'painted'),
    replaced_count: count((p) => p.status === 'replaced'),
    repair_count: count((p) => p.work_kind === 'repair'),
    replacement_required_count: count((p) => p.work_kind === 'replace'),
  };

  const previousExpenses = car.expenses;
  const previousBenefits = car.benefits;
  car.expenses = previousExpenses.filter((item) => item.origin === 'manual');
  const expense = (
    source: Pick<
      Schema['Expense'],
      'title' | 'origin' | 'technical_defect_id' | 'body_part_id' | 'source_comment'
    >,
    estimate?: number | null,
  ) => {
    const saved = previousExpenses.find(
      (value) =>
        value.origin === source.origin &&
        value.technical_defect_id === source.technical_defect_id &&
        value.body_part_id === source.body_part_id,
    );
    car.expenses.push({
      id: saved?.id ?? crypto.randomUUID(),
      amount: estimate === undefined ? (saved?.amount ?? null) : estimate,
      included: saved?.included ?? true,
      ...source,
    });
  };
  for (const defect of defects.filter((item) => item.requires_remediation)) {
    expense({
      origin: 'technical_defect',
      technical_defect_id: defect.id,
      body_part_id: null,
      title: defect.title,
      source_comment: defect.comment,
    }, defect.id === defectId ? defectEstimate?.body.estimated_work_amount : undefined);
  }
  for (const part of body_parts.filter((p) => p.work_kind)) {
    expense({
      origin: 'body_repair',
      technical_defect_id: null,
      body_part_id: part.part_id,
      title: (part.work_kind === 'replace' ? 'Замена: ' : 'Ремонт: ') + partNames[part.part_id],
      source_comment: part.comment,
    }, part.part_id === partEstimate?.params.part_id ? partEstimate.body.estimated_work_amount : undefined);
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

const checkLosses = [
  { route: 'accident-status', section: 'accidents', label: 'Проверка ДТП' },
  { route: 'technical-status', section: 'defects', label: 'Техническое состояние' },
  { route: 'legal', section: 'legal', label: 'Юридическая проверка' },
  { route: 'usage', section: 'usage', label: 'История эксплуатации' },
] as const;

export function losses(before: Car, after: Car | undefined, route: string) {
  type Loss = Schema['LossItem'];
  const items: Loss[] = [];
  let required = !after;
  const add = (
    kind: Loss['kind'],
    key: string,
    title: string,
    amount: Loss['amount'] = null,
    included: Loss['included'] = null,
  ) => items.push({ kind, key, title, amount, included });

  if (!after) add('car', before.id, before.listing.brand + ' ' + before.listing.model);

  for (const [group, kind] of [['expenses', 'expense'], ['benefits', 'benefit']] as const) {
    const surviving = new Set(after?.[group].map((item) => item.id));
    for (const item of before[group]) {
      if (surviving.has(item.id) || (after && item.origin === 'manual')) continue;
      add(kind, item.id, item.title, item.amount, item.included);
      if (kind === 'expense' ? item.amount !== null : item.included && (item.amount ?? 0) > 0) {
        required = true;
      }
    }
  }

  for (const check of checkLosses) {
    if (after && check.route !== route) continue;
    const { section, label } = check;
    if (section === 'legal' || section === 'usage') {
      const previous = before[section];
      const current = after?.[section];
      const commentLost = current && previous.comment !== null && current.comment === null;
      if (previous.status === 'unchecked' || current?.status === previous.status) continue;
      if (current?.status === 'found' && !commentLost) continue;
      required = true;
      add('inspection', section, label);
      if (commentLost) add('inspection', section + '.comment', 'Комментарий к проверке');
      for (const category of previous.categories) {
        add(section === 'legal' ? 'legal_category' : 'usage_category', category, category);
      }
    } else {
      const status = section === 'accidents' ? 'accident_status' : 'technical_status';
      if (before[status] === 'unchecked' || after?.[status] === before[status]) continue;
      if (after?.[status] === 'found') continue;
      if (before[section].length) required = true;
      add('inspection', section, label);
      if (section === 'accidents') {
        for (const event of before.accidents) {
          add('accident', event.id, event.date_or_period || event.description || 'ДТП');
        }
      } else {
        for (const defect of before.defects) add('defect', defect.id, defect.title);
      }
    }
  }

  if (!after) {
    for (const part of before.body_parts) {
      if (part.status !== 'unchecked') add('body_part', part.part_id, 'Осмотр ' + partNames[part.part_id]);
    }
  }
  return required ? items : [];
}
