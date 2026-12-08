import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { offerAssessment } from '@/entities/comparison/economy';
import { importError, type WriteFlow } from '@/entities/comparison/useWrite';
import { rubles } from '@/entities/comparison/presentation';
import { project } from '@/mocks/aggregate';
import { demoCars } from '@/mocks/demo';
import { ApiError, type DisplayConfirmation } from '@/shared/api/client';
import { formFor } from './forms';
import { NegotiationPanel } from './NegotiationPanel';
import { OperationDialog } from './RecordDialogs';

it('distinguishes an unchecked accident history from an explicitly clear check', () => {
  const car = demoCars('economy')[0]!;
  const editor = formFor(car, { section: 'accidents', item: 'status' })!;
  const status = editor.controls(editor.defaults).find((field) => field.name === 'status');
  expect(status?.options).toContainEqual(['unchecked', 'Не проверено', false]);
  expect(status?.options).toContainEqual(['clear', 'Не обнаружены', false]);
});

it('reports a missing price for a syntactically valid demo URL', () => {
  const error = new ApiError('http', 'missing_price', 'Нет цены', 422);
  expect(importError(error)).toBe('Не удалось получить цену автомобиля из объявления');
});

it('does not present a zero target as a positive price target', () => {
  const car = demoCars('economy')[0]!;
  car.economy.target_purchase_price = 0;
  expect(offerAssessment(car)).toEqual({ gap: null, direction: 'Нет положительной целевой стоимости' });
});

it('distinguishes absent, zero and positive seller discounts and displays deletion', () => {
  const car = demoCars('economy')[0]!;
  const onSave = vi.fn();
  const price = car.listing.price;
  const panel = (agreed: number | null) => {
    const saved = structuredClone(car);
    saved.negotiation.negotiated_price = agreed;
    project(saved);
    return (
      <NegotiationPanel
        car={saved}
        busy={false}
        onEdit={vi.fn()}
        onDirty={vi.fn()}
        onSave={onSave}
        onCancel={vi.fn()}
        onOpen={vi.fn()}
      />
    );
  };
  const display = render(panel(null));
  const priceInput = () => screen.getByRole('textbox', { name: 'Цена после переговоров, ₽' });
  const discount = () => screen.getByText(/^Скидка продавца/);
  expect(priceInput()).toHaveValue('');
  expect(discount()).toHaveTextContent('Скидка продавца —');
  expect(screen.queryByRole('button', { name: 'Удалить указанную цену' })).not.toBeInTheDocument();

  display.rerender(panel(price));
  expect(priceInput()).not.toHaveValue('');
  expect(discount()).toHaveTextContent('Скидка продавца 0 ₽');

  display.rerender(panel(price - 1_000));
  expect(discount()).toHaveTextContent('Скидка продавца ' + rubles(1_000).replace(/\s/g, ' '));
  fireEvent.click(screen.getByRole('button', { name: 'Удалить указанную цену' }));
  expect(onSave).toHaveBeenCalledWith(
    { route: '/api/cars/{car_id}/negotiation', method: 'delete', params: { car_id: car.id } },
    true,
  );

  display.rerender(panel(null));
  expect(priceInput()).toHaveValue('');
  expect(discount()).toHaveTextContent('Скидка продавца —');
});

it('renders unknown, zero, positive and excluded valuations in the loss dialog', () => {
  const items = [
    { kind: 'benefit', key: 'unknown', title: 'Неизвестная', amount: null, included: true },
    { kind: 'expense', key: 'zero', title: 'Нулевая', amount: 0, included: true },
    { kind: 'expense', key: 'positive', title: 'Положительная', amount: 300, included: true },
    { kind: 'expense', key: 'excluded', title: 'Исключённая', amount: 50, included: false },
  ];
  render(<OperationDialog flow={flowFor(items)} />);
  const row = (title: string) => within(screen.getByText(title).closest('li')!);
  expect(row('Неизвестная').getByText(/Без оценки/)).toBeVisible();
  expect(row('Нулевая').getByText(/0\s*₽/)).toBeVisible();
  expect(row('Положительная').getByText(/300\s*₽/)).toBeVisible();
  expect(row('Исключённая').getByText(/50\s*₽.*Не учитывается/)).toBeVisible();
});

it('shows a comment loss only when the server includes the field in its plan', () => {
  const car = demoCars('economy')[0]!;
  car.legal.comment = 'Синтетический текст';
  const display = render(<OperationDialog car={car} flow={flowFor([
    { kind: 'inspection', key: 'legal', title: 'Юридическая проверка', amount: null, included: null },
  ])} />);
  expect(screen.queryByText('Комментарий к проверке')).not.toBeInTheDocument();
  display.rerender(<OperationDialog car={car} flow={flowFor([
    { kind: 'inspection', key: 'legal.comment', title: 'Комментарий к проверке', amount: null, included: null },
  ])} />);
  expect(screen.getByText('Комментарий к проверке')).toBeVisible();
  expect(screen.queryByText('Синтетический текст')).not.toBeInTheDocument();
});

function flowFor(items: DisplayConfirmation['items']): WriteFlow {
  return {
    pending: false,
    error: undefined,
    plan: {
      revision: 1, items, before_total: 1_000, after_total: 700,
      confirmation_token: 'synthetic', expires_at: '2026-01-01T00:00:00Z',
    },
    submit: vi.fn(),
    confirm: vi.fn(),
    clear: vi.fn(),
    command: undefined,
  };
}
