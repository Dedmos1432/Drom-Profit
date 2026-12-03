import type { Car, Command, Part, Status } from '@/entities/comparison/contract';
import {
  bodyStatus,
  characteristic,
  fieldNames,
  legalLabels,
  rubles,
  usageLabels,
} from '@/entities/comparison/presentation';
import type { Entry } from '@/entities/comparison/presentation';
import {
  bodyStatuses,
  checks,
  inputs,
  isField,
  legalCategories,
  overrideInput,
  severities,
  usageCategories,
} from '@/entities/comparison/validation';
import { rublesText } from '@/shared/api/money';
import { z } from 'zod';

export type Draft = Record<string, string | boolean>;
export type Control = {
  name: string;
  label: string;
  kind?: 'text' | 'textarea' | 'number' | 'decimal' | 'checkbox' | 'radio' | 'select';
  options?: readonly (readonly [string, string, boolean?])[];
  placeholder?: string;
  maxLength?: number;
};

export type FormSpec = {
  title: string;
  defaults: Draft;
  controls: (draft: Draft) => Control[];
  command: (draft: Draft) => Command;
  description?: (draft: Draft) => string | undefined;
  summary?: (draft: Draft) => string | undefined;
  saveLabel?: string;
  inline?: boolean;
  requiresChange?: boolean;
};

const field = (
  name: string,
  label: string,
  options: Omit<Control, 'name' | 'label'> = {},
): Control => ({ name, label, ...options });
const comment = field('comment', 'Комментарий (необязательно)', {
  kind: 'textarea',
  maxLength: 4000,
});
const text = (value: string | boolean | undefined) =>
  typeof value === 'string' ? value.trim() : '';
const optional = (value: string | boolean | undefined) => text(value) || null;
const amountText = (value: number | null | undefined) =>
  value === undefined || value === null ? '' : String(value);

function invalid(name: string, message: string): never {
  throw new z.ZodError([{ code: 'custom', path: [name], message }]);
}

function amount(draft: Draft): number | null {
  const value = text(draft.amount);
  if (!value) return null;
  if (value.startsWith('-')) return invalid('amount', 'Сумма не может быть отрицательной');
  const result = rublesText.safeParse(value);
  if (!result.success) return invalid('amount', 'Укажите сумму в целых рублях');
  if (result.data > 1e12) return invalid('amount', 'Сумма превышает допустимый предел');
  return result.data;
}

function decimal(value: string) {
  return /^\d+(?:[.,]\d{1,3})?$/.test(value) ? Number(value.replace(',', '.')) : NaN;
}

export const statusLabels = {
  accidents: { unchecked: 'Не проверено', clear: 'Не обнаружены', found: 'Обнаружены ДТП' },
  technical: { unchecked: 'Не проверено', clear: 'Без замечаний', found: 'Обнаружены недостатки' },
  legal: { unchecked: 'Не проверено', clear: 'Риски не обнаружены', found: 'Обнаружены риски' },
  usage: {
    unchecked: 'Не проверено',
    clear: 'Особенности не выявлены',
    found: 'Выявлены особенности',
  },
};

export const severityLabels = {
  critical: 'Критичная',
  moderate: 'Средней критичности',
  minor: 'Некритичная',
  unknown: 'Не определена',
};

export function formFor(car: Car, target: Entry): FormSpec | undefined {
  const { section, item } = target;
  if (!item) return;
  const params = { car_id: car.id };
  const id = { ...params, item_id: item };
  const add = item === 'new';
  const modifying = add ? 'Добавление' : 'Редактирование';
  if (section === 'overrides' && isField(item)) {
    const saved = car.overrides.find((value) => value.field === item);
    const original = car.listing.characteristics[item];
    const radio = item === 'sunroof' || item === 'steering_side';
    const numeric = ['year', 'owner_count', 'mileage_km', 'power_hp', 'engine_volume_l'].includes(
      item,
    );
    const label =
      fieldNames[item] +
      (item === 'engine_volume_l'
        ? ', л'
        : item === 'mileage_km'
          ? ', км'
          : item === 'power_hp'
            ? ', л. с.'
            : '');
    return {
      title: 'Уточнение характеристики',
      defaults: {
        value: String(
          saved?.value ?? (item === 'owner_count' && original === 0 ? '' : original) ?? '',
        ),
        comment: saved?.comment ?? '',
      },
      description: () => 'Из объявления: ' + characteristic(item, original),
      summary: (draft) =>
        item === 'sunroof' && draft.value === 'yes'
          ? 'Люк будет добавлен в преимущества автомобиля'
          : undefined,
      controls: () => [
        field('value', label, {
          kind: radio
            ? 'radio'
            : item === 'engine_volume_l'
              ? 'decimal'
              : numeric
                ? 'number'
                : 'text',
          options:
            item === 'sunroof'
              ? [
                  ['yes', 'Есть'],
                  ['no', 'Нет'],
                ]
              : item === 'steering_side'
                ? [
                    ['left', 'Левый'],
                    ['right', 'Правый'],
                  ]
                : undefined,
        }),
        comment,
      ],
      command: (draft) => {
        const value = text(draft.value);
        const converted = !numeric
          ? value
          : item === 'engine_volume_l'
            ? decimal(value)
            : /^\d+$/.test(value.replace(/[ \u00a0\u202f]/g, ''))
              ? Number(value.replace(/[ \u00a0\u202f]/g, ''))
              : NaN;
        const parsed = overrideInput(item).safeParse({
          value: converted,
          comment: optional(draft.comment),
        });
        if (!parsed.success) invalid('value', 'Укажите допустимое значение характеристики');
        return {
          route: '/api/cars/{car_id}/overrides/{field}',
          method: 'put',
          params: { ...params, field: item },
          body: parsed.data,
        };
      },
    };
  }

  if (section === 'notes') {
    const saved = car.notes.find((record) => record.id === item);
    if (!add && !saved) return;
    return {
      title: modifying + ' заметки',
      saveLabel: 'Сохранить заметку',
      defaults: { title: saved?.title ?? '', text: saved?.text ?? '' },
      controls: () => [
        field('title', 'Заголовок (необязательно)', {
          placeholder: 'Например, вопросы продавцу',
          maxLength: 200,
        }),
        field('text', 'Текст заметки', {
          kind: 'textarea',
          placeholder: 'Запишите важную информацию…',
          maxLength: 20000,
        }),
      ],
      command: (draft) => {
        const body = inputs.notes.parse({ title: optional(draft.title), text: text(draft.text) });
        return add
          ? { route: '/api/cars/{car_id}/notes', method: 'post', params, body }
          : { route: '/api/cars/{car_id}/notes/{item_id}', method: 'put', params: id, body };
      },
    };
  }

  if (section === 'body') {
    const saved = car.body_parts.find((part) => part.part_id === item);
    if (!saved) return;
    return {
      title: 'Выбранная деталь',
      defaults: {
        status: saved.status,
        repair_required: saved.repair_required,
        paint_thickness_um: amountText(saved.paint_thickness_um),
        comment: saved.comment ?? '',
      },
      requiresChange: true,
      controls: (draft) => [
        field('status', 'Состояние детали', {
          kind: 'radio',
          options: bodyStatuses.map((status) => [status, bodyStatus[status]]),
        }),
        ...(draft.status === 'unchecked'
          ? []
          : [
              field('repair_required', 'Требуется ремонт', { kind: 'checkbox' }),
              field('paint_thickness_um', 'Толщина ЛКП, мкм (необязательно)', { kind: 'decimal' }),
              comment,
            ]),
      ],
      command: (draft) => {
        const reset = draft.status === 'unchecked';
        const paint = text(draft.paint_thickness_um);
        return {
          route: '/api/cars/{car_id}/body/{part_id}',
          method: 'put',
          params: { ...params, part_id: item },
          body: inputs.body.parse({
            status: draft.status,
            repair_required: !reset && !!draft.repair_required,
            paint_thickness_um: reset || !paint ? null : decimal(paint),
            comment: reset ? null : optional(draft.comment),
          }),
        };
      },
    };
  }

  if (section === 'benefits' && item === 'bargain') {
    const price = car.economy.listing_price;
    function parse(draft: Draft) {
      const result = amount(draft) ?? 0;
      if (result >= price) invalid('amount', 'Сумма торга должна быть меньше цены объявления');
      return result;
    }
    return {
      title: 'Торг с продавцом',
      defaults: { amount: car.economy.bargain ? String(car.economy.bargain) : '' },
      inline: true,
      requiresChange: true,
      controls: () => [field('amount', 'Сумма торга, ₽', { kind: 'number' })],
      summary: (draft) => {
        try {
          return 'Цена с учётом торга: ' + rubles(price - parse(draft));
        } catch {
          return undefined;
        }
      },
      command: (draft) => ({
        route: '/api/cars/{car_id}/bargain',
        method: 'put',
        params,
        body: { amount: parse(draft) },
      }),
    };
  }

  if (section === 'legal' || section === 'usage') {
    const inspection = car[section];
    const categories = section === 'legal' ? legalCategories : usageCategories;
    const selected = new Set<string>(inspection.categories);
    return {
      title: 'Результат проверки',
      requiresChange: true,
      defaults: {
        status: inspection.status,
        comment: inspection.comment ?? '',
        ...Object.fromEntries(
          categories.map((category) => ['cat_' + category, selected.has(category)]),
        ),
      },
      controls: (draft) => [
        field('status', 'Статус проверки', {
          kind: 'radio',
          options: checks.map((status) => [status, statusLabels[section][status]]),
        }),
        ...(draft.status === 'found'
          ? categories.map((v) =>
              field(
                'cat_' + v,
                section === 'legal'
                  ? legalLabels[v as keyof typeof legalLabels][0]
                  : usageLabels[v as keyof typeof usageLabels][0],
                { kind: 'checkbox' },
              ),
            )
          : []),
        ...(draft.status !== 'unchecked' ? [comment] : []),
      ],
      command: (draft) => {
        const value = {
          status: draft.status,
          categories: draft.status === 'found' ? categories.filter((v) => draft['cat_' + v]) : [],
          comment: draft.status === 'unchecked' ? null : optional(draft.comment),
        };
        return section === 'legal'
          ? {
              route: '/api/cars/{car_id}/legal',
              method: 'put',
              params,
              body: inputs.legal.parse(value),
            }
          : {
              route: '/api/cars/{car_id}/usage',
              method: 'put',
              params,
              body: inputs.usage.parse(value),
            };
      },
    };
  }

  if (section === 'accidents' || section === 'technical') {
    const accident = section === 'accidents';
    if (item === 'status') {
      const list = accident ? car.accidents : car.defects;
      return {
        title: 'Результат проверки',
        requiresChange: true,
        defaults: { status: accident ? car.accident_status : car.technical_status },
        controls: () => [
          field('status', 'Статус проверки', {
            kind: 'radio',
            options: checks.map((status) => [
              status,
              statusLabels[section][status],
              status === 'found' && !list.length,
            ]),
          }),
        ],
        command: (draft) => ({
          route: accident
            ? '/api/cars/{car_id}/accident-status'
            : '/api/cars/{car_id}/technical-status',
          method: 'put',
          params,
          body: inputs.status.parse({ status: draft.status as Status }),
        }),
      };
    }
    const a = car.accidents.find((record) => record.id === item);
    const d = car.defects.find((record) => record.id === item);
    if (!add && !(accident ? a : d)) return;
    return {
      title: modifying + (accident ? ' ДТП' : ' недостатка'),
      defaults: accident
        ? {
            period: a?.date_or_period ?? '',
            comment: a?.description ?? '',
            severity: a?.severity ?? 'unknown',
          }
        : { title: d?.title ?? '', comment: d?.comment ?? '', severity: d?.severity ?? 'unknown' },
      controls: () => [
        accident
          ? field('period', 'Дата или период (необязательно)', { maxLength: 200 })
          : field('title', 'Название недостатка', { maxLength: 200 }),
        accident
          ? field('comment', 'Описание повреждений (необязательно)', {
              kind: 'textarea',
              maxLength: 4000,
            })
          : comment,
        field('severity', 'Критичность', {
          kind: 'select',
          options: severities.map((severity) => [severity, severityLabels[severity]]),
        }),
      ],
      command: (draft) => {
        if (accident) {
          const body = inputs.accidents.parse({
            date_or_period: optional(draft.period),
            description: optional(draft.comment),
            severity: draft.severity,
          });
          return add
            ? { route: '/api/cars/{car_id}/accidents', method: 'post', params, body }
            : { route: '/api/cars/{car_id}/accidents/{item_id}', method: 'put', params: id, body };
        }
        const body = inputs.defects.parse({
          title: text(draft.title),
          comment: optional(draft.comment),
          severity: draft.severity,
        });
        return add
          ? { route: '/api/cars/{car_id}/defects', method: 'post', params, body }
          : { route: '/api/cars/{car_id}/defects/{item_id}', method: 'put', params: id, body };
      },
    };
  }

  if (section === 'expenses' || section === 'benefits') {
    const expense = section === 'expenses';
    const saved = car[section].find((record) => record.id === item);
    if (!add && !saved) return;
    const linked = saved && saved.origin !== 'manual';
    const position = expense ? 'расхода' : 'преимущества';
    return {
      title: linked ? 'Редактирование оценки ' + position : modifying + ' ' + position,
      saveLabel: expense ? 'Сохранить расход' : 'Сохранить преимущество',
      defaults: { title: saved?.title ?? '', amount: amountText(saved?.amount) },
      description: linked ? () => saved.title : undefined,
      controls: () => [
        ...(linked
          ? []
          : [
              field('title', expense ? 'Название расхода' : 'Название преимущества', {
                maxLength: 200,
              }),
            ]),
        field(
          'amount',
          expense
            ? 'Предполагаемая стоимость, ₽ (необязательно)'
            : 'Персональная ценность, ₽ (необязательно)',
          { kind: 'number' },
        ),
      ],
      command: (draft) => {
        const money = amount(draft);
        if (linked)
          return {
            route: expense
              ? '/api/cars/{car_id}/expenses/{item_id}/amount'
              : '/api/cars/{car_id}/benefits/{item_id}/amount',
            method: 'put',
            params: id,
            body: { amount: money },
          };
        const body = inputs.position.parse({ title: text(draft.title), amount: money });
        if (add)
          return {
            route: expense ? '/api/cars/{car_id}/expenses' : '/api/cars/{car_id}/benefits',
            method: 'post',
            params,
            body,
          };
        return {
          route: expense
            ? '/api/cars/{car_id}/expenses/{item_id}'
            : '/api/cars/{car_id}/benefits/{item_id}',
          method: 'put',
          params: id,
          body,
        };
      },
    };
  }
}

export function reportForm(car: Car): FormSpec {
  return {
    title: 'Ссылка на отчёт',
    inline: true,
    defaults: { url: car.report_url ?? '' },
    controls: () => [
      field('url', 'Ссылка на отчёт', { placeholder: 'https://…', maxLength: 2048 }),
    ],
    command: (draft) => ({
      route: '/api/cars/{car_id}/report',
      method: 'put',
      params: { car_id: car.id },
      body: inputs.report.parse({ url: text(draft.url) }),
    }),
  };
}

export function deleteRecord(car: Car, target: Entry): Command | undefined {
  const { section, item } = target;
  if (!item) return;
  if (section === 'overrides')
    return {
      route: '/api/cars/{car_id}/overrides/{field}',
      method: 'delete',
      params: { car_id: car.id, field: item },
    };
  if (section === 'all' || section === 'body' || section === 'legal' || section === 'usage') return;
  const routes = {
    expenses: '/api/cars/{car_id}/expenses/{item_id}',
    benefits: '/api/cars/{car_id}/benefits/{item_id}',
    accidents: '/api/cars/{car_id}/accidents/{item_id}',
    technical: '/api/cars/{car_id}/defects/{item_id}',
    notes: '/api/cars/{car_id}/notes/{item_id}',
  } as const;
  return { route: routes[section], method: 'delete', params: { car_id: car.id, item_id: item } };
}

export function selectedPart(car: Car, item: string | undefined): Part {
  return car.body_parts.find((part) => part.part_id === item) ?? car.body_parts[0]!;
}
