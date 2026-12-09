import type { Car, Schema } from '@/entities/comparison/contract';
import {
  bodyStateLabels,
  characteristic,
  fieldNames,
  legalLabels,
  partNames,
  plural,
  rubles,
  usageLabels,
} from '@/entities/comparison/presentation';
import type { Entry, Section } from '@/entities/comparison/presentation';
import { statusLabels } from './forms';

export type RecordRow = {
  entry: Entry & { item: string };
  title: string;
  detail?: string;
  severity?: Car['defects'][number]['severity'];
  amount?: number | null;
  included?: boolean;
  canDelete?: boolean;
  source?: Entry;
  sourceLabel?: string;
  change?: { original: string; saved: string };
};

const benefitSources: Record<NonNullable<Schema['Benefit']['source_key']>, Entry> = {
  sunroof: { section: 'overrides', item: 'sunroof' },
  accidents_clear: { section: 'accidents', item: 'status' },
  legal_clear: { section: 'legal', item: 'status' },
  usage_clear: { section: 'usage', item: 'status' },
  body_clear: { section: 'body' },
  technical_clear: { section: 'technical', item: 'status' },
};
const sourceLabels = {
  sunroof: 'Уточнения · Люк',
  accidents_clear: 'ДТП',
  legal_clear: 'Юридическая информация',
  usage_clear: 'История эксплуатации',
  body_clear: 'Состояние кузова',
  technical_clear: 'Техническое состояние',
};

export function rows(car: Car, section: Section): RecordRow[] {
  const entry = (item: string) => ({ section, item });
  switch (section) {
    case 'overrides':
      return car.overrides.map((v) => ({
        entry: entry(v.field),
        title: fieldNames[v.field],
        detail: characteristic(v.field, v.value) + (v.comment ? ' · ' + v.comment : ''),
        canDelete: true,
      }));
    case 'expenses':
      return car.expenses.map((v) => {
        const source = v.technical_defect_id
          ? ({ section: 'technical', item: v.technical_defect_id } as const)
          : v.body_part_id
            ? ({ section: 'body', item: v.body_part_id } as const)
            : undefined;
        return {
          entry: entry(v.id),
          title: v.title,
          detail: v.source_comment ?? undefined,
          amount: v.amount,
          canDelete: !source,
          included: v.included,
          source,
          sourceLabel:
            v.origin === 'technical_defect'
              ? 'Техническое состояние'
              : v.origin === 'body_repair'
                ? 'Состояние кузова'
                : 'Добавлено вручную',
        };
      });
    case 'benefits':
      return car.benefits.map((v) => ({
        entry: entry(v.id),
        title: v.title,
        canDelete: v.origin === 'manual',
        included: v.included,
        amount: v.amount,
        source: v.source_key ? benefitSources[v.source_key] : undefined,
        sourceLabel: v.source_key ? sourceLabels[v.source_key] : 'Добавлено вручную',
      }));
    case 'body':
      return car.body_parts
        .filter((v) => v.status !== 'unchecked')
        .map((v) => ({
          entry: entry(v.part_id),
          title: partNames[v.part_id],
          detail: [
            v.status !== 'original' || !v.work_kind ? bodyStateLabels[v.status] : '',
            v.work_kind ? bodyStateLabels[v.work_kind] : '',
            v.paint_thickness_um === null ? '' : v.paint_thickness_um + ' мкм',
            v.comment,
          ]
            .filter(Boolean)
            .join(' · '),
        }));
    case 'technical':
    case 'accidents': {
      const accidents = section === 'accidents';
      const status = accidents ? car.accident_status : car.technical_status;
      const records: RecordRow[] = accidents
        ? car.accidents.map((v) => ({
            entry: entry(v.id),
            title: v.date_or_period ?? 'ДТП',
            canDelete: true,
            detail: v.description ?? undefined,
            severity: v.severity,
          }))
        : car.defects.map((v) => ({
            entry: entry(v.id),
            title: v.title,
            canDelete: true,
            detail: v.comment ?? undefined,
            severity: v.severity,
            amount: car.expenses.find((expense) => expense.technical_defect_id === v.id)?.amount,
          }));
      return status === 'clear'
        ? [{ entry: entry('status'), title: statusLabels[section].clear }]
        : records;
    }
    case 'legal':
    case 'usage': {
      const check = car[section];
      if (check.status === 'unchecked') return [];
      const categories =
        section === 'legal'
          ? car.legal.categories.map((value) => legalLabels[value][0])
          : car.usage.categories.map((value) => usageLabels[value][0]);
      return [
        {
          entry: entry('status'),
          title: statusLabels[section][check.status],
          detail: [...categories, check.comment].filter(Boolean).join(' · '),
        },
      ];
    }
    case 'notes':
      return car.notes.map((v) => ({
        entry: entry(v.id),
        title: v.title ?? 'Заметка',
        detail: v.text,
        canDelete: true,
      }));
    default:
      return [];
  }
}

export function overviewRows(car: Car, section: Section): RecordRow[] {
  if (section === 'overrides') {
    return car.overrides.map(({ field, value, comment }) => ({
      entry: { section, item: field },
      title: fieldNames[field],
      change: {
        original: characteristic(field, car.listing.characteristics[field] ?? null),
        saved: characteristic(field, value),
      },
      detail: comment ?? undefined,
    }));
  }
  if (section === 'negotiation') {
    const { negotiated_price: price, seller_discount: discount } = car.negotiation;
    return price === null
      ? []
      : [
          {
            entry: { section, item: 'price' },
            title: 'Цена после переговоров',
            detail: discount === null ? undefined : 'Скидка продавца ' + rubles(discount),
            amount: price,
          },
        ];
  }
  const list = rows(car, section);
  if (section === 'benefits')
    return [...list.filter((row) => row.source), ...list.filter((row) => !row.source)];
  if ((section === 'legal' || section === 'usage') && car[section].status === 'found') {
    const check = car[section];
    const labels = { ...legalLabels, ...usageLabels };
    const categories: RecordRow[] = check.categories.map((category) => ({
      entry: { section, item: 'cat_' + category },
      title: labels[category][0],
    }));
    if (check.comment) {
      categories.push({
        entry: { section, item: 'status' },
        title: 'Комментарий к проверке',
        detail: check.comment,
      });
    }
    return categories;
  }
  return list;
}

const count = (value: number, singular: string, few: string, many: string) =>
  value + ' ' + plural(value, singular, few, many);

export function overviewSummary(
  car: Car,
  section: Exclude<Section, 'all'>,
): { caption: string; amount?: number } {
  const { economy } = car;
  switch (section) {
    case 'negotiation':
      return { caption: '', amount: car.negotiation.negotiated_price ?? undefined };
    case 'overrides':
      return { caption: count(car.overrides.length, 'запись', 'записи', 'записей') };
    case 'expenses':
      return {
        caption: count(car.expenses.length, 'запись', 'записи', 'записей'),
        amount: economy.expenses_total,
      };
    case 'benefits': {
      const positions = car.benefits.length;
      const caption = count(positions, 'преимущество', 'преимущества', 'преимуществ');
      const priced = car.benefits.some((benefit) => benefit.included && benefit.amount !== null);
      return { caption, amount: priced ? economy.benefits_total : undefined };
    }
    case 'body':
      return {
        caption: `Проверено ${car.body_summary.checked_count} из ${car.body_parts.length} деталей`,
      };
    case 'technical':
      return {
        caption: car.defects.length
          ? count(car.defects.length, 'недостаток', 'недостатка', 'недостатков')
          : statusLabels.technical[car.technical_status],
      };
    case 'accidents':
      return {
        caption: car.accidents.length
          ? count(car.accidents.length, 'происшествие', 'происшествия', 'происшествий')
          : statusLabels.accidents[car.accident_status],
      };
    case 'legal':
      return {
        caption:
          car.legal.status === 'found'
            ? count(car.legal.categories.length, 'риск', 'риска', 'рисков')
            : statusLabels.legal[car.legal.status],
      };
    case 'usage':
      return {
        caption:
          car.usage.status === 'found'
            ? count(car.usage.categories.length, 'особенность', 'особенности', 'особенностей')
            : statusLabels.usage[car.usage.status],
      };
    case 'notes':
      return { caption: count(car.notes.length, 'запись', 'записи', 'записей') };
  }
}
