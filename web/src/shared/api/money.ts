import { z } from 'zod';

export const MONEY_LIMIT = 1_000_000_000_000;
export const MONEY_LIMIT_LABEL = new Intl.NumberFormat('ru-RU').format(MONEY_LIMIT) + ' ₽';
export const MONEY_INPUT_FIELDS = new Set(['price', 'market_valuation', 'amount', 'estimated_work_amount', 'negotiated_price']);

const integerLiteral = /^-?(?:0|[1-9][0-9]*)$/;
const integer = z.int({ error: 'Укажите целое число рублей.' });
export const moneyAmount = integer
  .min(0, 'Сумма должна быть не меньше нуля.')
  .max(MONEY_LIMIT, 'Сумма не должна превышать ' + MONEY_LIMIT_LABEL + '.');

function integerForValidation(literal: string) {
  const value = Number(literal);
  if (Number.isSafeInteger(value)) return value === 0 ? 0 : value;
  // Preserve the range error for a well-formed huge integer. This value
  // exceeds every monetary maximum and cannot pass any monetary schema.
  return literal.startsWith('-') ? -Number.MAX_SAFE_INTEGER : Number.MAX_SAFE_INTEGER;
}

export const rublesText = z
  .string()
  .trim()
  .regex(/^(?:[0-9]+|[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+)$/, 'Укажите целое число рублей.')
  .transform((text) => integerForValidation(text.replace(/[ \u00a0\u202f]/g, '')));

export async function parseMoneyJson(
  text: string,
  fields: ReadonlySet<string> = MONEY_INPUT_FIELDS,
) {
  const { LosslessNumber, parse } = await import('lossless-json');
  return parse(
    text,
    (key, value) => {
      if (!(value instanceof LosslessNumber)) return value;
      if (!fields.has(key)) return Number(value.value);
      // Leave noninteger tokens as nonnumbers so the schema reports a type
      // error even when the original token would round to an integer.
      return integerLiteral.test(value.value) ? integerForValidation(value.value) : value;
    },
    { onDuplicateKey: ({ newValue }) => newValue },
  );
}
