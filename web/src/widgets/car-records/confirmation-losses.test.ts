import { describe, expect, it } from 'vitest';
import { demoCars } from '@/mocks/demo';
import type { Car, Confirmation, Schema } from '@/entities/comparison/contract';
import { legalLabels, partNames, usageLabels } from '@/entities/comparison/presentation';
import { confirmationLosses, lossTitle } from './confirmation-losses';

type Loss = Schema['LossItem'];
const carFixture = (index = 0) => demoCars('showcase')[index]!;
const loss = (
  kind: Loss['kind'],
  key: string,
  title: string,
  amount: number | null = null,
  included: boolean | null = null,
): Loss => ({ kind, key, title, amount, included });
const plan = (car: Car, items: Loss[]): Confirmation => ({
  revision: car.revision,
  items,
  confirmation_token: 'fixture-confirmation-token',
  expires_at: '2026-12-02T00:05:00Z',
  before_total: 2237000,
  after_total: 2225000,
});

describe('confirmation consequences', () => {
  it('localizes every typed category and body part without exposing unknown keys', () => {
    for (const [key, labels] of Object.entries(legalLabels))
      expect(lossTitle(loss('legal_category', key, key))).toBe(labels[1]);
    for (const [key, labels] of Object.entries(usageLabels))
      expect(lossTitle(loss('usage_category', key, key))).toBe(labels[1]);
    for (const [key, title] of Object.entries(partNames))
      expect(lossTitle(loss('body_part', key, key))).toContain(title);
    expect(lossTitle(loss('legal_category', 'pledge', 'pledge'))).toBe('Залог');
    expect(lossTitle(loss('usage_category', 'future-key', 'future-key'))).toBe('Категория истории эксплуатации');
    expect(lossTitle({ ...loss('car', 'unknown-key', 'internal'), kind: 'new_kind' })).toBe('Связанная запись');
  });

  it('keeps equal titles as separate defects and attaches each expense by its source ID', () => {
    const car = carFixture();
    const [first, second] = car.defects;
    const a = car.expenses.find((expense) => expense.technical_defect_id === first!.id)!;
    const b = car.expenses.find((expense) => expense.technical_defect_id === second!.id)!;
    const same = 'Одинаковое название';
    const firstExpense = loss('expense', a.id, same, 12000, true);
    const secondExpense = loss('expense', b.id, same, 0, false);
    const firstDefect = loss('defect', first!.id, same);
    const secondDefect = loss('defect', second!.id, same);
    const confirmation = plan(car, [firstExpense, secondDefect, secondExpense, firstDefect]);

    expect(confirmationLosses(confirmation, car)).toEqual([
      { item: secondDefect, related: [secondExpense] },
      { item: firstDefect, related: [firstExpense] },
    ]);
    expect(confirmation.items).toHaveLength(4);
    expect(confirmationLosses(confirmation, { ...car, revision: car.revision + 1 })).toHaveLength(
      4,
    );
  });

  it('groups a body repair while retaining the amount and every independent accident or risk', () => {
    const car = carFixture();
    const expense = car.expenses.find((position) => position.body_part_id)!;
    const part = loss('body_part', expense.body_part_id!, 'Задний бампер');
    const repair = loss('expense', expense.id, expense.title, expense.amount, expense.included);
    const crash = loss('accident', car.accidents[0]!.id, 'ДТП');
    const legal = loss('legal_category', 'other', 'Другое');
    const usage = loss('usage_category', 'other', 'Другое');
    const sunroof = car.benefits.find((benefit) => benefit.source_key === 'sunroof')!;
    const benefit = loss('benefit', sunroof.id, sunroof.title, 15000, true);
    expect(
      confirmationLosses(plan(car, [part, crash, repair, legal, usage, benefit]), car),
    ).toEqual([
      { item: part, related: [repair] },
      { item: crash, related: [] },
      { item: legal, related: [] },
      { item: usage, related: [] },
      { item: benefit, related: [] },
    ]);
  });

  it('attaches automatic benefits to their associated inspections by source', () => {
    const car = carFixture(1);
    const benefit = car.benefits.find((item) => item.source_key === 'legal_clear')!;
    const inspection = loss('inspection', 'legal', 'Юридическая проверка');
    const other = loss('inspection', 'usage', 'История эксплуатации');
    const estimate = loss('benefit', benefit.id, benefit.title, 12000, true);
    expect(confirmationLosses(plan(car, [inspection, other, estimate]), car)).toEqual([
      { item: inspection, related: [estimate] },
      { item: other, related: [] },
    ]);
  });
});
