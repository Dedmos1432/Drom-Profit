import type { Car, Command, Schema } from '@/entities/comparison/contract';

function replace<T>(items: T[], index: number, entry: T) {
  items.splice(index < 0 ? items.length : index, index < 0 ? 0 : 1, entry);
}

function changeCollection<T extends { id: string }>(
  items: T[],
  command:
    | { method: 'post'; body: Omit<T, 'id'> }
    | { method: 'put'; body: Omit<T, 'id'>; params: { item_id: string } }
    | { method: 'delete'; params: { item_id: string } },
) {
  if (command.method === 'post') {
    items.push({ ...command.body, id: crypto.randomUUID() } as T);
    return true;
  }
  const index = items.findIndex((entry) => entry.id === command.params.item_id);
  if (index < 0) return false;
  if (command.method === 'delete') items.splice(index, 1);
  else Object.assign(items[index]!, command.body);
  return true;
}

type Position = {
  id: string;
  title: string;
  amount: number | null;
  included: boolean;
  origin: string;
};
type PositionCommand = {
  method: 'put' | 'delete';
  route: string;
  body?: { title?: string; amount?: number | null; included?: boolean };
  params: { item_id: string };
};
function changePosition(items: Position[], command: PositionCommand) {
  const index = items.findIndex((item) => item.id === command.params.item_id);
  const position = items[index];
  if (!position) return 'not_found';
  const linked = command.route.endsWith('/amount') || command.route.endsWith('/inclusion');
  if (linked === (position.origin === 'manual')) return 'validation_error';
  if (command.method === 'delete') items.splice(index, 1);
  else Object.assign(position, command.body);
}

export function change(car: Car, cmd: Command): string | undefined {
  switch (cmd.route) {
    case '/api/cars/{car_id}/overrides/{field}': {
      const field = cmd.params.field as Schema['Override']['field'];
      const index = car.overrides.findIndex((value) => value.field === field);
      if (cmd.method === 'delete') {
        if (index >= 0) car.overrides.splice(index, 1);
      } else {
        const { value, comment = null } = cmd.body;
        replace(car.overrides, index, { field, value, comment } as Schema['Override']);
      }
      break;
    }
    case '/api/cars/{car_id}/report':
      car.report_url = cmd.method === 'delete' ? null : cmd.body.url;
      break;
    case '/api/cars/{car_id}/negotiation':
      if (cmd.method === 'put' && cmd.body.negotiated_price > car.listing.price)
        return 'validation_error';
      car.negotiation.negotiated_price = cmd.method === 'put' ? cmd.body.negotiated_price : null;
      break;
    case '/api/cars/{car_id}/legal':
      car.legal = { ...cmd.body, comment: cmd.body.comment ?? null };
      break;
    case '/api/cars/{car_id}/usage':
      car.usage = { ...cmd.body, comment: cmd.body.comment ?? null };
      break;
    case '/api/cars/{car_id}/accident-status':
      if (cmd.body.status === 'found' && !car.accidents.length) return 'validation_error';
      if (cmd.body.status !== 'found') car.accidents = [];
      car.accident_status = cmd.body.status;
      break;
    case '/api/cars/{car_id}/technical-status':
      if (cmd.body.status === 'found' && !car.defects.length) return 'validation_error';
      if (cmd.body.status !== 'found') car.defects = [];
      car.technical_status = cmd.body.status;
      break;
    case '/api/cars/{car_id}/accidents':
    case '/api/cars/{car_id}/accidents/{item_id}':
      if (!changeCollection(car.accidents, cmd)) return 'not_found';
      car.accident_status = car.accidents.length ? 'found' : 'unchecked';
      break;
    case '/api/cars/{car_id}/defects':
    case '/api/cars/{car_id}/defects/{item_id}': {
      const defect = cmd.method === 'put'
        ? car.defects.find(({ id }) => id === cmd.params.item_id)
        : undefined;
      if (cmd.method !== 'delete' && cmd.body.estimated_work_amount != null &&
          !(cmd.body.requires_remediation ?? defect?.requires_remediation ?? true))
        return 'estimated_work_amount';
      const updated =
        cmd.method === 'delete'
          ? changeCollection(car.defects, cmd)
          : changeCollection(car.defects, {
              ...cmd,
              body: {
                title: cmd.body.title, severity: cmd.body.severity, comment: cmd.body.comment ?? null,
                requires_remediation: cmd.body.requires_remediation ?? defect?.requires_remediation ?? true,
              },
            });
      if (!updated) return 'not_found';
      car.technical_status = car.defects.length ? 'found' : 'unchecked';
      break;
    }
    case '/api/cars/{car_id}/notes':
    case '/api/cars/{car_id}/notes/{item_id}':
      if (!changeCollection(car.notes, cmd)) return 'not_found';
      break;
    case '/api/cars/{car_id}/body/{part_id}': {
      const index = car.body_parts.findIndex((value) => value.part_id === cmd.params.part_id);
      if (index < 0) return 'not_found';
      const previous = car.body_parts[index]!;
      const { status, paint_thickness_um, comment, repair_required } = cmd.body;
      const work = cmd.body.work_kind;
      if (work === undefined && repair_required === false && status !== 'unchecked' &&
          previous.work_kind === 'replace') return 'work_kind';
      const work_kind = work !== undefined
        ? work
        : repair_required ? (previous.work_kind ?? 'repair') : null;
      car.body_parts[index] = {
        ...previous, status, paint_thickness_um, comment: comment ?? null,
        work_kind, repair_required: work_kind !== null,
      };
      break;
    }
    case '/api/cars/{car_id}/expenses':
      car.expenses.push({
        id: crypto.randomUUID(),
        ...cmd.body,
        included: true,
        origin: 'manual',
        body_part_id: null,
        technical_defect_id: null,
        source_comment: null,
      });
      break;
    case '/api/cars/{car_id}/benefits':
      car.benefits.push({
        id: crypto.randomUUID(),
        ...cmd.body,
        included: true,
        origin: 'manual',
        source_key: null,
      });
      break;
    case '/api/cars/{car_id}/expenses/{item_id}':
    case '/api/cars/{car_id}/expenses/{item_id}/amount':
    case '/api/cars/{car_id}/expenses/{item_id}/inclusion':
      return changePosition(car.expenses, cmd);
    case '/api/cars/{car_id}/benefits/{item_id}':
    case '/api/cars/{car_id}/benefits/{item_id}/amount':
    case '/api/cars/{car_id}/benefits/{item_id}/inclusion':
      return changePosition(car.benefits, cmd);
  }
}
