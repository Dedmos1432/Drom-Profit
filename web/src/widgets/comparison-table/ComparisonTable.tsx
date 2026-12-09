import {
  ChevronDown,
  FileText,
  Info,
  Layers,
  MessageCircle,
  Pencil,
  Plus,
  Trash2,
} from 'lucide-react';
import { Fragment, useEffect, useRef, useState } from 'react';
import type { CSSProperties, ReactNode, RefObject } from 'react';
import type { Car, Field, Schema } from '@/entities/comparison/contract';
import {
  carName,
  carPlace,
  characteristic,
  fieldNames,
  isDemoListing,
  legalLabels,
  plural,
  rubles,
  usageLabels,
} from '@/entities/comparison/presentation';
import type { Entry } from '@/entities/comparison/presentation';
import {
  offerAssessment,
  signedRubles,
  targetLabel,
  unpricedExpenses,
} from '@/entities/comparison/economy';
import { severities } from '@/entities/comparison/validation';
import { VehiclePhoto } from '@/entities/vehicle/VehiclePhoto';
import { Button, IconButton } from '@/shared/ui';
import { BodyDiagram } from '@/widgets/car-records/BodyDiagram';
import { OutLink } from '@/widgets/car-records/RecordDialogs';
import styles from './ComparisonTable.module.css';

function ListingLink({ car }: { car: Car }) {
  if (isDemoListing(car.listing.listing_url)) {
    return (
      <a
        className={styles.name}
        href={import.meta.env.BASE_URL + 'demo-showcase.html#' + car.listing.listing_id}
        target="_blank"
        rel="noopener noreferrer"
      >
        {carName(car)}
      </a>
    );
  }
  return <OutLink href={car.listing.listing_url} className={styles.name}>{carName(car)}</OutLink>;
}

type Open = (car: Car, target: Entry | 'description' | 'report' | 'remove') => void;
type Tone = 'neutral' | 'warning' | 'positive' | 'danger' | 'info' | 'painted' | 'replaced' | 'bodyRepair';
type Block = 'economy' | 'notes' | 'features';
type Column = (car: Car) => ReactNode;

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`${styles.badge} ${styles[tone]}`}>{children}</span>;
}

function WrapMoney({ text }: { text: string }) {
  // Break at the digit-group boundaries when a very large amount reaches 230 px.
  return text.replace(/ (?=₽)/u, '\u00a0').split(/(?<=[\u00a0\u202f])(?=\d)/u).map((part, index) => (
    <Fragment key={index}>
      {index !== 0 && <wbr />}
      {part}
    </Fragment>
  ));
}

function MoneyActions({ car, open }: { car: Car; open: Open }) {
  const { economy } = car;
  const knownExpense = car.expenses.some(({ included, amount }) => included && amount !== null);
  const knownBenefit = car.benefits.some(({ included, amount }) => included && amount !== null);
  const unknown = economy.unpriced_expense_count;
  const unknownLabel = unknown ? unpricedExpenses(unknown) : undefined;
  const expense = !car.expenses.length ? '+ Расходы'
    : knownExpense ? (economy.red_tag_amount > 0 ? '+' : '') + rubles(economy.red_tag_amount)
    : unknown ? 'Оценить расходы' : 'Расходы';
  const benefit = !car.benefits.length ? '+ Преимущества'
    : knownBenefit ? rubles(economy.green_tag_amount) : 'Преимущества';
  return (
    <>
      <Action className={styles.expensePill}
        label={[expense, 'Расходы', carName(car), unknownLabel].filter(Boolean).join(' · ')}
        title={knownExpense ? undefined : unknownLabel}
        onClick={() => open(car, { section: 'expenses' })}>
        <span><WrapMoney text={expense} /></span>
        {knownExpense && unknown > 0 && <small>{unknown} не оценено</small>}
      </Action>
      <Action className={styles.benefitPill}
        label={benefit + ' · Преимущества · ' + carName(car)}
        onClick={() => open(car, { section: 'benefits' })}>
        <span><WrapMoney text={benefit} /></span>
      </Action>
    </>
  );
}

function Action({
  children,
  onClick,
  label,
  title,
  className = '',
}: {
  children: ReactNode;
  onClick: () => void;
  label?: string;
  title?: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      className={`${styles.action} ${className}`}
      aria-label={label}
      title={title}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

const extraFields: Field[] = [
  'body_type',
  'trim',
  'sunroof',
  'steering_side',
  'fuel_type',
  'engine_volume_l',
  'power_hp',
  'transmission',
  'drive_type',
];

function valueCell(car: Car, field: Field, open: Open) {
  const value = car.effective_characteristics[field];
  const original = car.listing.characteristics[field];
  const edited = car.overrides.some((v) => v.field === field);
  return (
    <Action
      onClick={() => open(car, { section: 'overrides', item: field })}
      label={fieldNames[field] + ' · ' + carName(car) + ' · ' + characteristic(field, value)}
      className={edited || value === null ? styles.edited : styles.original}
    >
      {edited && original !== null && <del>{characteristic(field, original)}</del>}
      <span>
        {value === null ? '+ Указать' : characteristic(field, value)}{' '}
        {value !== null && <Pencil aria-hidden="true" size={14} />}
      </span>
    </Action>
  );
}

const severityText = {
  critical: {
    accidents: ['критичное', 'критичных', 'критичных'],
    technical: ['критичный', 'критичных', 'критичных'],
    tone: 'danger',
  },
  moderate: {
    accidents: ['средней критичности', 'средней критичности', 'средней критичности'],
    technical: ['средней критичности', 'средней критичности', 'средней критичности'],
    tone: 'warning',
  },
  minor: {
    accidents: ['некритичное', 'некритичных', 'некритичных'],
    technical: ['некритичный', 'некритичных', 'некритичных'],
    tone: 'warning',
  },
  unknown: {
    accidents: ['без оценки критичности', 'без оценки критичности', 'без оценки критичности'],
    technical: ['без оценки критичности', 'без оценки критичности', 'без оценки критичности'],
    tone: 'neutral',
  },
} as const;

function severityTags(
  status: Schema['StatusInput']['status'],
  list: { severity: Schema['Accident']['severity'] }[],
  section: 'accidents' | 'technical',
) {
  if (status === 'unchecked') return <Badge>Не проверено</Badge>;
  if (status === 'clear')
    return (
      <Badge tone="positive">{section === 'accidents' ? 'Не обнаружено' : 'Без замечаний'}</Badge>
    );
  return severities.map((severity) => {
    const count = list.filter((value) => value.severity === severity).length;
    const def = severityText[severity];
    const [one, few, many] = def[section];
    return count ? (
      <Badge key={severity} tone={def.tone}>
        {count} {plural(count, one, few, many)}
      </Badge>
    ) : null;
  });
}

function bodyTags(car: Car) {
  const {
    checked_count: checked,
    normal_count: normal,
    painted_count: painted,
    replaced_count: replaced,
    repair_count: repairs,
    replacement_required_count: replacements,
    all_clear: clear,
  } = car.body_summary;
  if (!checked) return <Badge>Не проверено</Badge>;
  return (
    <>
      {repairs > 0 && (
        <Badge tone="bodyRepair">
          Ремонт {repairs} {repairs === 1 ? 'детали' : 'деталей'}
        </Badge>
      )}
      {replacements > 0 && <Badge tone="danger">Требуется замена: {replacements}</Badge>}
      {painted > 0 && (
        <Badge tone="painted">
          {painted} {painted === 1 ? 'окрашена' : 'окрашены'}
        </Badge>
      )}
      {replaced > 0 && (
        <Badge tone="replaced">
          {replaced} {replaced === 1 ? 'заменена' : 'заменены'}
        </Badge>
      )}
      {clear ? (
        <Badge tone="positive">Без замечаний</Badge>
      ) : (
        normal > 0 &&
        !repairs &&
        !replacements &&
        !painted &&
        !replaced && (
          <Badge tone="positive">
            {normal} {plural(normal, 'деталь', 'детали', 'деталей')} в норме
          </Badge>
        )
      )}
      <span className={styles.caption}>Проверено {checked} из 13</span>
    </>
  );
}

function PreliminaryTotal() {
  return (
    <span className={styles.caption} title="Расходы без суммы не входят в числовой итог">
      Предварительный итог{' '}
      <Info size={12} aria-label="Расходы без суммы не входят в числовой итог" />
    </span>
  );
}

function ComparisonViewport({
  cars,
  scrollRef,
  children,
}: {
  cars: Car[];
  scrollRef: RefObject<HTMLDivElement | null>;
  children: ReactNode;
}) {
  const [compact, setCompact] = useState(false);
  const photoEndRef = useRef<HTMLDivElement>(null);
  const compactScrollRef = useRef<HTMLDivElement>(null);
  const cornerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const marker = photoEndRef.current;
    if (!marker || typeof IntersectionObserver === 'undefined') return;

    const observer = new IntersectionObserver(([entry]) => {
      if (entry) setCompact(entry.boundingClientRect.bottom <= 0);
    });
    observer.observe(marker);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const viewport = scrollRef.current;
    const frame = viewport?.parentElement;
    const header = compactScrollRef.current;
    if (!viewport || !frame || !header) return;

    const scrollBothAxes = (event: WheelEvent) => {
      // Browsers can consume both deltas on the inner horizontal scroller.
      if (
        event.ctrlKey ||
        !event.cancelable ||
        !event.deltaX ||
        (!event.deltaY && !event.composedPath().includes(header)) ||
        viewport.scrollWidth <= viewport.clientWidth
      )
        return;

      event.preventDefault();
      const page = event.deltaMode === WheelEvent.DOM_DELTA_PAGE;
      const unit =
        event.deltaMode === WheelEvent.DOM_DELTA_LINE
          ? Number.parseFloat(getComputedStyle(viewport).lineHeight)
          : 1;
      viewport.scrollBy(event.deltaX * (page ? viewport.clientWidth : unit), 0);
      window.scrollBy(0, event.deltaY * (page ? window.innerHeight : unit));
    };

    frame.addEventListener('wheel', scrollBothAxes, { passive: false });
    return () => frame.removeEventListener('wheel', scrollBothAxes);
  }, [scrollRef]);

  return (
    <div
      className={styles.comparison}
      data-compact={compact}
      style={
        {
          '--car-count': cars.length,
          '--car-fill': cars.length === 1 ? 0.5 : cars.length <= 5 ? 1 : 0,
        } as CSSProperties
      }
    >
      <div ref={photoEndRef} className={styles.photoEnd} aria-hidden="true" />
      <div className={styles.compact} aria-hidden={!compact} inert={!compact}>
        <div
          ref={compactScrollRef}
          className={styles.compactScroll}
          onScroll={(event) => {
            if (scrollRef.current) scrollRef.current.scrollLeft = event.currentTarget.scrollLeft;
          }}
          onFocus={(event) => {
            if (!cornerRef.current || !event.target.matches(':focus-visible')) return;

            const viewport = event.currentTarget;
            const cornerRight = cornerRef.current.getBoundingClientRect().right;
            const link = event.target.getBoundingClientRect();
            const viewportRight = viewport.getBoundingClientRect().right;
            if (link.left < cornerRight || link.right > viewportRight)
              viewport.scrollLeft += link.left - cornerRight;
          }}
        >
          <div className={styles.compactGrid}>
            <div ref={cornerRef} className={styles.corner} />
            {cars.map((car) => (
              <div key={car.id} className={styles.compactCar}>
                <ListingLink car={car} />
              </div>
            ))}
          </div>
        </div>
      </div>
      <div
        ref={scrollRef}
        className={styles.scroll}
        tabIndex={0}
        role="region"
        aria-label="Таблица сравнения"
        onFocus={(event) => {
          const { target, currentTarget } = event;
          if (!compact || target === currentTarget || !target.matches(':focus-visible')) return;
          const head = target.closest('thead');
          if (head) {
            window.scrollBy(0, head.getBoundingClientRect().top);
            return;
          }

          const headerBottom = compactScrollRef.current?.getBoundingClientRect().bottom ?? 0;
          const controlTop = target.getBoundingClientRect().top;
          if (controlTop < headerBottom) window.scrollBy(0, controlTop - headerBottom - 4);
        }}
        onScroll={(event) => {
          if (compactScrollRef.current)
            compactScrollRef.current.scrollLeft = event.currentTarget.scrollLeft;
        }}
      >
        {children}
      </div>
    </div>
  );
}

export function ComparisonTable({
  cars,
  open,
  scrollRef,
  onEconomyOpen,
}: {
  cars: Car[];
  open: Open;
  scrollRef: RefObject<HTMLDivElement | null>;
  onEconomyOpen?: () => void;
}) {
  const [expanded, setExpanded] = useState({ notes: false, economy: false, features: false });

  function row(
    label: string,
    render: Column,
    options: {
      block?: Block;
      detail?: boolean;
      bold?: boolean;
      emphasis?: boolean;
      priceDetail?: boolean;
    } = {},
  ) {
    const { block, detail, bold, emphasis, priceDetail } = options;
    return (
      <tr
        key={label}
        data-comparison-block={block}
        data-price-detail={priceDetail || undefined}
        className={
          detail
            ? emphasis
              ? styles.targetRow
              : styles.detail
            : block
              ? expanded[block]
                ? styles.expanded
                : styles.collapsed
              : undefined
        }
      >
        <th scope="row">
          {block ? (
            <button
              type="button"
              aria-expanded={expanded[block]}
              className={styles.disclose}
              onClick={() => {
                if (block === 'economy' && !expanded.economy) onEconomyOpen?.();
                setExpanded((previous) => ({ ...previous, [block]: !previous[block] }));
              }}
            >
              {label}
              <ChevronDown size={16} aria-hidden="true" />
            </button>
          ) : (
            label
          )}
        </th>
        {cars.map((car) => (
          <td key={car.id} className={bold ? styles.bold : undefined}>
            {render(car)}
          </td>
        ))}
      </tr>
    );
  }

  return (
    <ComparisonViewport cars={cars} scrollRef={scrollRef}>
      <table className={styles.table} aria-label="Сравнение автомобилей">
        <colgroup>
          <col className={styles.labels} />
          {cars.map((car) => (
            <col key={car.id} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <th scope="col" aria-label="Параметр" />
            {cars.map((car) => (
              <th
                scope="col"
                key={car.id}
                aria-label={carName(car)}
                data-car-id={car.id}
                tabIndex={-1}
              >
                <div className={styles.vehicleHead}>
                  <VehiclePhoto value={car.listing.image_url} className={styles.photo} />
                  <IconButton
                    icon={<Trash2 />}
                    label={'Удалить ' + carName(car)}
                    className={styles.tool}
                    onClick={() => open(car, 'remove')}
                  />
                  <ListingLink car={car} />
                  {isDemoListing(car.listing.listing_url) && (
                    <span className={styles.demoOrigin}>Демо</span>
                  )}
                  <div className={styles.place}>
                    {carPlace(car) ? (
                      <>
                        {car.effective_characteristics.year !== null && (
                          <Action
                            className={styles.caption}
                            onClick={() => open(car, { section: 'overrides', item: 'year' })}
                          >
                            {car.effective_characteristics.year}
                          </Action>
                        )}
                        {car.effective_characteristics.year !== null &&
                          car.effective_characteristics.city !== null &&
                          ' · '}
                        {car.effective_characteristics.city !== null && (
                          <Action
                            className={styles.caption}
                            onClick={() => open(car, { section: 'overrides', item: 'city' })}
                          >
                            {car.effective_characteristics.city}
                          </Action>
                        )}
                      </>
                    ) : (
                      <span className={styles.caption}>Год и город не указаны</span>
                    )}
                  </div>
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {row('Описание', (car) =>
            car.listing.description_status === 'available' ? (
              <Action onClick={() => open(car, 'description')}>
                <FileText size={16} aria-hidden="true" /> Читать описание
              </Action>
            ) : (
              <span className={styles.caption}>
                {car.listing.description_status === 'absent'
                  ? 'Нет описания'
                  : 'Описание недоступно'}
              </span>
            ),
          )}
          {row('Отчёт', (car) =>
            car.report_url ? (
              <span className={styles.inline}>
                <OutLink href={car.report_url} className={styles.reportButton}>
                  Открыть отчёт
                </OutLink>
                <IconButton
                  icon={<Pencil />}
                  label={'Управлять ссылкой на отчёт · ' + carName(car)}
                  className={styles.tool}
                  onClick={() => open(car, 'report')}
                />
              </span>
            ) : (
              <Action onClick={() => open(car, 'report')}>+ Добавить ссылку</Action>
            ),
          )}
          {row('Записи', (car) => (
            <Button
              className={styles.recordsButton}
              data-records={car.has_user_records}
              variant="primary"
              icon={car.has_user_records ? <Layers /> : <Plus />}
              onClick={() => open(car, { section: 'all' })}
            >
              {car.has_user_records ? 'Все записи' : 'Добавить информацию'}
            </Button>
          ))}
          {row(
            'Заметки',
            (car) => (
              <Action
                onClick={() =>
                  open(car, { section: 'notes', item: car.notes.length ? undefined : 'new' })
                }
              >
                <MessageCircle size={14} aria-hidden="true" />{' '}
                {car.notes.length ? `Текстовые (${car.notes.length})` : '+ Заметка'}
              </Action>
            ),
            { block: 'notes' },
          )}
          {expanded.notes &&
            row(
              'Текстовые заметки',
              (car) =>
                car.notes.length ? (
                  <div className={styles.noteList}>
                    {car.notes.map((note) => (
                      <Action
                        key={note.id}
                        onClick={() => open(car, { section: 'notes', item: note.id })}
                      >
                        {note.title && <strong>{note.title}</strong>}
                        <span className={styles.noteText}>{note.text}</span>
                      </Action>
                    ))}
                  </div>
                ) : (
                  <span className={styles.caption}>Нет заметок</span>
                ),
              { detail: true },
            )}
          {row(
            'Итоговая стоимость',
            (car) => {
              const { economy } = car;
              const amount =
                economy.comparison_total < 0
                  ? signedRubles(economy.comparison_total)
                  : rubles(economy.comparison_total);
              return (
                <>
                  <div className={styles.total}>
                    <div>
                      <Action
                        className={styles.totalAction}
                        label={`Итоговая стоимость · ${carName(car)} · ${amount}`}
                        onClick={() => open(car, { section: 'negotiation', item: 'price' })}
                      >
                        <WrapMoney text={amount} />
                      </Action>
                      {economy.unpriced_expense_count > 0 && <PreliminaryTotal />}
                    </div>
                    <div className={styles.tagStack}>
                      <MoneyActions car={car} open={open} />
                    </div>
                  </div>
                  {economy.comparison_total < 0 && (
                    <p className={styles.caption}>
                      Персональная ценность преимуществ превышает затраты на приобретение
                    </p>
                  )}
                </>
              );
            },
            { block: 'economy' },
          )}
          {expanded.economy && (
            <>
              {row('Цена объявления', (car) => rubles(car.economy.listing_price), {
                detail: true,
                priceDetail: true,
              })}
              {row(
                'Рыночная оценка Дрома',
                ({ listing }) => (
                  <span className={styles.secondary}>
                    {listing.market_valuation === null
                      ? 'Нет данных'
                      : rubles(listing.market_valuation)}
                  </span>
                ),
                { detail: true, priceDetail: true },
              )}
              {row(
                'Цена после переговоров',
                (car) => (
                  <Action onClick={() => open(car, { section: 'negotiation', item: 'price' })}>
                    {car.negotiation.negotiated_price === null
                      ? '+ Указать цену'
                      : rubles(car.negotiation.negotiated_price)}
                  </Action>
                ),
                { detail: true, priceDetail: true },
              )}
              {row(
                'Необходимые вложения',
                (car) => (
                  <Action onClick={() => open(car, { section: 'expenses' })}>
                    {car.economy.expenses_total ? (
                      <span className={styles.dangerText}>
                        +{rubles(car.economy.expenses_total)}
                      </span>
                    ) : car.economy.expense_count ? (
                      <span className={styles.original}>{rubles(0)}</span>
                    ) : (
                      '+ Добавить'
                    )}
                  </Action>
                ),
                { detail: true, priceDetail: true },
              )}
              {row(
                'Ценность преимуществ',
                (car) => (
                  <Action
                    className={styles.benefitValue}
                    onClick={() => open(car, { section: 'benefits' })}
                  >
                    {car.economy.benefits_total > 0 && (
                      <span className={styles.positiveText}>
                        −{rubles(car.economy.benefits_total)}
                      </span>
                    )}
                    {car.economy.included_benefit_count ? (
                      <span>
                        {car.economy.included_benefit_count}{' '}
                        {plural(
                          car.economy.included_benefit_count,
                          'преимущество',
                          'преимущества',
                          'преимуществ',
                        )}
                      </span>
                    ) : car.economy.benefit_count ? (
                      <span className={styles.original}>{rubles(0)}</span>
                    ) : (
                      '+ Добавить'
                    )}
                  </Action>
                ),
                { detail: true, priceDetail: true },
              )}
              {row('Затраты на приобретение', (car) => rubles(car.economy.acquisition_cost), {
                detail: true,
                priceDetail: true,
                bold: true,
              })}
              {row(
                'Ориентир для торга',
                (car) => (
                  <Action
                    className={styles.economicValue}
                    onClick={() => open(car, { section: 'negotiation', item: 'target' })}
                  >
                    {car.economy.is_provisional && (
                      <span className={styles.secondary}>{targetLabel(true)}</span>
                    )}
                    <strong>
                      {car.economy.target_purchase_price > 0
                        ? rubles(car.economy.target_purchase_price)
                        : '—'}
                    </strong>
                  </Action>
                ),
                { detail: true, priceDetail: true, emphasis: true },
              )}
              {row(
                'Разница с ориентиром для торга',
                (car) => {
                  const { gap, direction } = offerAssessment(car);
                  return (
                    <Action
                      className={styles.economicValue}
                      onClick={() => open(car, { section: 'negotiation', item: 'assessment' })}
                    >
                      {gap !== null && <strong>{signedRubles(gap)}</strong>}
                      <span className={styles.secondary}>{direction}</span>
                      {car.economy.is_provisional && (
                        <span className={styles.secondary}>Предварительная оценка</span>
                      )}
                    </Action>
                  );
                },
                { detail: true, priceDetail: true },
              )}
            </>
          )}
          {row('Пробег', (car) => valueCell(car, 'mileage_km', open))}
          {row('Количество владельцев', (car) => valueCell(car, 'owner_count', open))}
          {row('ДТП', (car) => (
            <Action className={styles.tags} onClick={() => open(car, { section: 'accidents' })}>
              {severityTags(car.accident_status, car.accidents, 'accidents')}
            </Action>
          ))}
          {row('Юридическая информация', (car) => (
            <Action className={styles.tags} onClick={() => open(car, { section: 'legal' })}>
              {car.legal.status === 'found' ? (
                car.legal.categories.map((v) => (
                  <Badge key={v} tone="danger">
                    {legalLabels[v][1]}
                  </Badge>
                ))
              ) : (
                <Badge tone={car.legal.status === 'clear' ? 'positive' : 'neutral'}>
                  {car.legal.status === 'clear' ? 'Нет рисков' : 'Не проверено'}
                </Badge>
              )}
            </Action>
          ))}
          {row('История эксплуатации', (car) => (
            <Action className={styles.tags} onClick={() => open(car, { section: 'usage' })}>
              {car.usage.status === 'found' ? (
                car.usage.categories.map((v) => (
                  <Badge key={v} tone="warning">
                    {usageLabels[v][1]}
                  </Badge>
                ))
              ) : (
                <Badge tone={car.usage.status === 'clear' ? 'positive' : 'neutral'}>
                  {car.usage.status === 'clear' ? 'Не выявлены' : 'Не проверено'}
                </Badge>
              )}
            </Action>
          ))}
          {row('Состояние кузова', (car) => (
            <button
              type="button"
              className={`${styles.action} ${styles.body}`}
              aria-label={
                'Состояние кузова · ' +
                carName(car) +
                ' · проверено ' +
                car.body_summary.checked_count +
                ' из 13'
              }
              onClick={() => open(car, { section: 'body' })}
            >
              <BodyDiagram parts={car.body_parts} compact />
              <span className={styles.bodySummary}>{bodyTags(car)}</span>
            </button>
          ))}
          {row('Техническое состояние', (car) => (
            <Action className={styles.tags} onClick={() => open(car, { section: 'technical' })}>
              {severityTags(car.technical_status, car.defects, 'technical')}
            </Action>
          ))}
          {row('Дополнительные характеристики', () => null, { block: 'features' })}
          {expanded.features &&
            extraFields.map((field) => (
              <Fragment key={field}>
                {row(fieldNames[field], (car) => valueCell(car, field, open), { detail: true })}
              </Fragment>
            ))}
        </tbody>
      </table>
    </ComparisonViewport>
  );
}
