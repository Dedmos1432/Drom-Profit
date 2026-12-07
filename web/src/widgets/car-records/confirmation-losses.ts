import type { Car, Schema } from '@/entities/comparison/contract';

import { legalLabels, partNames, usageLabels } from '@/entities/comparison/presentation';

import type { DisplayConfirmation } from '@/shared/api/client';

type Loss = DisplayConfirmation['items'][number];
type Group = { item: Loss; related: Loss[] };

const inspectionLabels = {
  legal: 'Юридическая проверка',
  usage: 'История эксплуатации',
  accidents: 'Проверка ДТП',
  defects: 'Техническое состояние',
  technical: 'Техническая проверка',
  'legal.comment': 'Комментарий к проверке',
  'usage.comment': 'Комментарий к проверке',
} as const;

const lossFallback = {
  accident: 'Запись о ДТП',
  defect: 'Технический недостаток',
  legal_category: 'Категория юридического риска',
  usage_category: 'Категория истории эксплуатации',
  inspection: 'Проверка автомобиля',
  body_part: 'Осмотр детали кузова',
  expense: 'Расход',
  benefit: 'Преимущество',
  car: 'Автомобиль',
} satisfies Record<Schema['LossItem']['kind'], string>;

function lookup<T>(labels: Record<string, T>, key: string): T | undefined {
  return Object.hasOwn(labels, key) ? labels[key] : undefined;
}

export function lossTitle(item: Loss) {
  switch (item.kind) {
    case 'legal_category':
      return lookup(legalLabels, item.key)?.[1] ?? lossFallback.legal_category;
    case 'usage_category':
      return lookup(usageLabels, item.key)?.[1] ?? lossFallback.usage_category;
    case 'inspection':
      return lookup(inspectionLabels, item.key) ?? lossFallback.inspection;
    case 'body_part': {
      const part = lookup(partNames, item.key);
      return part ? 'Осмотр · ' + part : lossFallback.body_part;
    }
    default: {
      const fallback = lookup(lossFallback, item.kind);
      return fallback ? item.title.trim() || fallback : 'Связанная запись';
    }
  }
}

function identity(kind: Loss['kind'], key: string) {
  return kind + ':' + key;
}

const inspectionKeys = {
  accidents_clear: 'accidents',
  legal_clear: 'legal',
  usage_clear: 'usage',
  technical_clear: 'defects',
} as const;

export function confirmationLosses(plan: DisplayConfirmation, car?: Car): Group[] {
  const groups = new Map(
    plan.items.map((item) => [identity(item.kind, item.key), { item, related: [] as Loss[] }]),
  );
  if (car?.revision !== plan.revision) return [...groups.values()];

  const parts = plan.items.filter((item) => item.kind === 'body_part');
  for (const item of plan.items) {
    let parent: Group | undefined;
    if (item.kind === 'expense') {
      const position = car.expenses.find((expense) => expense.id === item.key);
      if (position?.technical_defect_id) {
        parent = groups.get(identity('defect', position.technical_defect_id));
      } else if (position?.body_part_id) {
        parent = groups.get(identity('body_part', position.body_part_id));
      }
    } else if (item.kind === 'benefit') {
      const source = car.benefits.find((benefit) => benefit.id === item.key)?.source_key;
      if (source === 'body_clear' && parts.length === 1 && parts[0]) {
        parent = groups.get(identity('body_part', parts[0].key));
      } else if (source && source in inspectionKeys) {
        parent = groups.get(
          identity('inspection', inspectionKeys[source as keyof typeof inspectionKeys]),
        );
      }
    }
    if (parent) {
      parent.related.push(item);
      groups.delete(identity(item.kind, item.key));
    }
  }
  return [...groups.values()];
}
