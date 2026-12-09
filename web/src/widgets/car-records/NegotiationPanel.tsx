import { useEffect, useRef, useState } from 'react';
import type { Car, Command } from '@/entities/comparison/contract';
import { offerAssessment, targetLabel, unpricedExpenses } from '@/entities/comparison/economy';
import { formatNumber, rubles } from '@/entities/comparison/presentation';
import type { Entry } from '@/entities/comparison/presentation';
import { rublesText } from '@/shared/api/money';
import { Button, Input } from '@/shared/ui';
import styles from './NegotiationPanel.module.css';

function fieldError(reason: string | undefined) {
  switch (reason) {
    case 'out_of_range':
    case 'invalid_negative':
      return 'Цена должна быть больше 0 ₽';
    case 'invalid_value':
      return 'Цена не должна превышать цену объявления';
    default:
      return 'Укажите цену в целых рублях';
  }
}

export function NegotiationPanel({
  car,
  busy,
  focus,
  serverFieldError,
  onEdit,
  onDirty,
  onSave,
  onCancel,
  onOpen,
}: {
  car: Car;
  busy: boolean;
  focus?: string;
  serverFieldError?: string;
  onEdit: () => void;
  onDirty: (dirty: boolean) => void;
  onSave: (command: Command, removing?: boolean) => void;
  onCancel: () => void;
  onOpen: (entry: Entry) => void;
}) {
  const { economy, listing, negotiation } = car;
  const { negotiated_price: saved, seller_discount: discount } = negotiation;
  const listingPrice = economy.listing_price;
  const stored = saved === null ? '' : formatNumber(saved);
  const [draft, setDraft] = useState<string>();
  const input = useRef<HTMLInputElement>(null);
  const target = useRef<HTMLDivElement>(null);
  const assessment = useRef<HTMLDivElement>(null);
  useEffect(() => {
    queueMicrotask(() => {
      const element =
        focus === 'price'
          ? input.current
          : focus === 'target'
            ? target.current
            : focus === 'assessment'
              ? assessment.current
              : null;
      element?.focus({ preventScroll: true });
      element?.scrollIntoView?.({ block: 'nearest' });
    });
  }, [focus]);

  const value = draft ?? stored;
  const parsed = rublesText.safeParse(value);
  const price = parsed.success ? parsed.data : null;
  const dirty = draft !== undefined && value !== stored;
  const error = dirty
    ? price === null
      ? fieldError(/^-[0-9]+$/.test(value.trim()) ? 'invalid_negative' : 'invalid_integer')
      : price < 1
        ? fieldError('out_of_range')
        : price > listingPrice
          ? fieldError('invalid_value')
          : undefined
    : undefined;
  const fieldMessage = serverFieldError ? fieldError(serverFieldError) : error;
  const canSave = !busy && dirty && !fieldMessage && price !== null && price !== saved;
  const previewDiscount = dirty && price !== saved;
  const displayedDiscount = previewDiscount
    ? fieldMessage || price === null
      ? null
      : listingPrice - price
    : discount;
  const { gap, direction } = offerAssessment(car);
  const directionText =
    gap === null
      ? direction
      : saved === null
        ? `${direction}${gap === 0 ? '' : ' на ' + rubles(Math.abs(gap))}`
        : gap === 0
          ? direction
          : `${rubles(Math.abs(gap))} ${direction.toLowerCase()}`;
  const route = '/api/cars/{car_id}/negotiation';
  const params = { car_id: car.id };

  return (
    <div className={styles.columns}>
      <section className={styles.column}>
        <div>
          <h3>Первоначальная цена</h3>
          <strong className={styles.amount}>{rubles(listingPrice)}</strong>
          {listing.market_valuation !== null && (
            <p className={styles.market}>
              Рыночная оценка Дрома <span>{rubles(listing.market_valuation)}</span>
            </p>
          )}
        </div>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            if (canSave)
              onSave({ route, method: 'put', params, body: { negotiated_price: price } });
          }}
        >
          <h3>Результат переговоров</h3>
          <p className={styles.description}>
            Укажите минимальную цену, на которую согласен продавец.
          </p>
          <Input
            ref={input}
            name="negotiated_price"
            label="Цена после переговоров, ₽"
            inputMode="numeric"
            value={value}
            disabled={busy}
            error={fieldMessage}
            onChange={(event) => {
              const next = event.target.value;
              setDraft(next === stored ? undefined : next);
              onDirty(next !== stored);
              onEdit();
            }}
          />
          <div className={styles.actions}>
            <Button variant="secondary" disabled={busy || !dirty} onClick={onCancel}>
              Отмена
            </Button>
            <Button type="submit" disabled={!canSave}>
              {busy ? 'Сохраняем…' : 'Сохранить'}
            </Button>
          </div>
          <div className={styles.result}>
            <span>
              Скидка продавца {displayedDiscount === null ? '—' : rubles(displayedDiscount)}
              {previewDiscount && displayedDiscount !== null && ' (по черновику)'}
            </span>
            {saved !== null && (
              <button
                type="button"
                className={styles.remove}
                disabled={busy}
                onClick={() => onSave({ route, method: 'delete', params }, true)}
              >
                Удалить указанную цену
              </button>
            )}
          </div>
        </form>
      </section>
      <section className={styles.column}>
        <div>
          <h3>Расчёт ориентира для торга</h3>
          <div className={styles.calculation}>
            <div className={styles.factors}>
              <div>
                <span>Необходимые вложения</span>
                <strong className={styles.expense}>{rubles(economy.expenses_total)}</strong>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onOpen({ section: 'expenses' })}
                >
                  Открыть расходы
                </button>
              </div>
              <div>
                <span>Ценность преимуществ</span>
                <strong className={styles.benefit}>{rubles(economy.benefits_total)}</strong>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onOpen({ section: 'benefits' })}
                >
                  Открыть преимущества
                </button>
              </div>
            </div>
            {economy.is_provisional && (
              <div className={styles.warning}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onOpen({ section: 'expenses' })}
                >
                  {unpricedExpenses(economy.unpriced_expense_count)}
                </button>
                <p>Ориентир для торга может измениться после уточнения расходов</p>
              </div>
            )}
            <div ref={target} tabIndex={-1} className={styles.target}>
              <span>{targetLabel(economy.is_provisional)}</span>
              <strong className={styles.amount}>
                {economy.target_purchase_price > 0 ? rubles(economy.target_purchase_price) : '—'}
              </strong>
            </div>
          </div>
        </div>
        <div ref={assessment} tabIndex={-1}>
          <h3>
            {economy.is_provisional ? 'Предварительная оценка предложения' : 'Оценка предложения'}
          </h3>
          <p
            className={styles.assessment}
            data-direction={gap === null || gap === 0 ? 'neutral' : gap > 0 ? 'above' : 'below'}
          >
            {previewDiscount && gap !== null && (
              <span className={styles.assessmentBasis}>
                {saved === null ? 'По цене объявления' : 'По сохранённой цене'}
              </span>
            )}
            {directionText}
          </p>
        </div>
      </section>
    </div>
  );
}
