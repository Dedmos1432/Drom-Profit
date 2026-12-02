import type { Car, Confirmation, Schema } from '@/entities/comparison/contract';

type Loss = Schema['LossItem'];
type Group = { item: Loss; related: Loss[] };

function identity(kind: Loss['kind'], key: string) {
  return kind + ':' + key;
}

const inspectionKeys = {
  accidents_clear: 'accidents',
  legal_clear: 'legal',
  usage_clear: 'usage',
  technical_clear: 'technical',
} as const;

export function confirmationLosses(plan: Confirmation, car?: Car): Group[] {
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
