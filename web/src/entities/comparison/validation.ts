import { z } from 'zod';
import dictionary from '../../../../shared/override-fields.json';
import { moneyAmount } from '@/shared/api/money';
import type { Field } from './contract';

export const legalCategories = [
  'registration_restrictions',
  'pledge',
  'arrest',
  'wanted',
  'document_issues',
  'other',
] as const;
export const usageCategories = [
  'taxi',
  'carsharing',
  'commercial',
  'driving_school',
  'other',
] as const;
export const checks = ['unchecked', 'clear', 'found'] as const;
export const severities = ['critical', 'moderate', 'minor', 'unknown'] as const;
export const workKinds = ['repair', 'replace'] as const;
export const bodyStatuses = ['unchecked', 'original', 'painted', 'replaced'] as const;

export const textField = (max: number) => z.string().trim().min(1, 'Заполните поле.').max(max);
const comment = textField(4000).nullable();
const optionalComment = comment.optional().transform((value) => value ?? null);
const amount = moneyAmount.nullable();
const decimals = (value: number) => Math.round(value * 1000) / 1000 === value;

export const reportUrl = z
  .string()
  .trim()
  .max(2048)
  .refine((value) => {
    if (!/^https?:\/\/[^/]/i.test(value) || /[\s\\]/.test(value)) return false;
    const url = URL.parse(value);
    return Boolean(url?.hostname && !url.username && !url.password);
  }, 'Укажите корректную ссылку');

function inspection<const T extends readonly [string, ...string[]]>(categories: T) {
  return z
    .strictObject({
      status: z.enum(checks),
      categories: z.array(z.enum(categories)),
      comment: optionalComment,
    })
    .superRefine((value, ctx) => {
      if (
        new Set(value.categories).size !== value.categories.length ||
        (value.status === 'found' ? !value.categories.length : !!value.categories.length)
      ) {
        ctx.addIssue({
          code: 'custom',
          path: ['categories'],
          message: 'Выберите подходящие категории.',
        });
      }
      if (value.status === 'unchecked' && value.comment !== null) {
        ctx.addIssue({ code: 'custom', path: ['comment'], message: 'Очистите комментарий.' });
      }
    })
    .transform((value) => ({
      ...value,
      categories: (categories as readonly T[number][]).filter((category) =>
        value.categories.includes(category),
      ),
    }));
}

export const inputs = {
  import: z.strictObject({ url: textField(2048) }),
  report: z.strictObject({ url: reportUrl }),
  negotiation: z.strictObject({ negotiated_price: moneyAmount.min(1) }),
  legal: inspection(legalCategories),
  usage: inspection(usageCategories),
  status: z.strictObject({ status: z.enum(checks) }),
  accidents: z.strictObject({
    date_or_period: textField(200).nullable(),
    description: comment,
    severity: z.enum(severities),
  }),
  defects: z.strictObject({
    title: textField(200),
    comment: optionalComment,
    severity: z.enum(severities),
    requires_remediation: z.boolean().optional(),
    estimated_work_amount: amount.optional(),
  }).refine((value) => value.requires_remediation !== false || value.estimated_work_amount == null, {
    path: ['estimated_work_amount'], message: 'Укажите необходимость устранения.',
  }),
  notes: z.strictObject({ title: textField(200).nullable(), text: textField(20000) }),
  position: z.strictObject({ title: textField(200), amount }),
  amount: z.strictObject({ amount }),
  inclusion: z.strictObject({ included: z.boolean() }),
  body: z
    .strictObject({
      status: z.enum(bodyStatuses),
      repair_required: z.boolean().optional(),
      work_kind: z.enum(workKinds).nullable().optional(),
      estimated_work_amount: amount.optional(),
      paint_thickness_um: z
        .number()
        .min(0)
        .max(100000)
        .refine(decimals, 'До трёх знаков после запятой.')
        .nullable(),
      comment: optionalComment,
    })
    .superRefine((v, ctx) => {
      const issue = (field: string, message: string) =>
        ctx.addIssue({ code: 'custom', path: [field], message });
      const works = v.work_kind === undefined ? v.repair_required : v.work_kind !== null;
      if (works === undefined) issue('work_kind', 'Выберите состояние детали.');
      if (v.work_kind !== undefined && v.repair_required !== undefined && v.repair_required !== works)
        issue('repair_required', 'Указаны несовместимые состояния.');
      if (!works && v.estimated_work_amount != null)
        issue('estimated_work_amount', 'Укажите необходимые работы.');
      if (v.status === 'unchecked' && (works || v.paint_thickness_um !== null || v.comment !== null))
        issue('status', 'Сброс проверки очищает все поля детали.');
    }),
};

export function overrideValue(field: Field) {
  const constraints = dictionary.fields[field].json_schema;
  if ('enum' in constraints) return z.enum(constraints.enum);
  if (constraints.type === 'integer' && 'minimum' in constraints) {
    return z
      .int()
      .min(constraints.minimum)
      .max(field === 'year' ? new Date().getUTCFullYear() : constraints.maximum);
  }
  if (field === 'engine_volume_l') return z.number().gt(0).max(100).refine(decimals);
  if ('maxLength' in constraints) return textField(constraints.maxLength);
  throw new Error('Missing constraints for ' + field);
}

export function overrideInput(field: Field) {
  return z.strictObject({ value: overrideValue(field), comment: optionalComment });
}

export function isField(field: string): field is Field {
  return Object.hasOwn(dictionary.fields, field);
}
