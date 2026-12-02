import type { Car, Schema } from '@/entities/comparison/contract';
import {
  bodyStatus,
  characteristic,
  fieldNames,
  legalLabels,
  partNames,
  rubles,
  usageLabels,
} from '@/entities/comparison/presentation';
import type { Entry, Section } from '@/entities/comparison/presentation';
import { severityLabels, statusLabels } from './forms';

export type RecordRow = {
  entry: Entry & { item: string };
  title: string;
  detail?: string;
  amount?: number | null;
  included?: boolean;
  canDelete?: boolean;
  source?: Entry;
  sourceLabel?: string;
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
            bodyStatus[v.status],
            v.repair_required ? 'Требуется ремонт' : '',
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
            detail: [severityLabels[v.severity], v.description].filter(Boolean).join(' · '),
          }))
        : car.defects.map((v) => ({
            entry: entry(v.id),
            title: v.title,
            canDelete: true,
            detail: [severityLabels[v.severity], v.comment].filter(Boolean).join(' · '),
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

export function overviewRows(car: Car, section: Section) {
  const list = rows(car, section);
  if (section === 'benefits' && car.economy.bargain > 0) {
    return [
      {
        entry: { section, item: 'bargain' },
        title: 'Торг с продавцом',
        detail: rubles(car.economy.bargain),
      },
      ...list,
    ];
  }
  return list;
}
