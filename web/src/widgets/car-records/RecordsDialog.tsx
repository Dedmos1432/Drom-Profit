import {
  ArrowRightLeft,
  ArrowRight,
  Calculator,
  CarFront,
  ChevronDown,
  Clock3,
  Layers,
  MessageCircle,
  Pencil,
  Plus,
  Shield,
  ThumbsUp,
  Tag,
  Trash2,
  TriangleAlert,
  Wrench,
} from 'lucide-react';
import { useId, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type { Car, Command } from '@/entities/comparison/contract';
import {
  fieldNames,
  partNames,
  plural,
  rubles,
  sectionNames,
} from '@/entities/comparison/presentation';
import type { Entry, Section } from '@/entities/comparison/presentation';
import { saveError } from '@/entities/comparison/useWrite';
import type { WriteFlow } from '@/entities/comparison/useWrite';
import { Alert, Button, IconButton, Radio, Select } from '@/shared/ui';
import { BodyDiagram } from './BodyDiagram';
import { checks } from '@/entities/comparison/validation';
import type { Status } from '@/entities/comparison/contract';
import { deleteRecord, formFor, selectedPart, severityLabels, statusLabels } from './forms';
import { NegotiationPanel } from './NegotiationPanel';
import { RecordForm } from './RecordForm';
import { CarModal, useLeave } from './RecordDialogs';
import { overviewRows, overviewSummary, rows } from './record-rows';
import type { RecordRow } from './record-rows';
import styles from './Records.module.css';

const sectionGroups = [
  [
    ['overrides', ArrowRightLeft],
    ['negotiation', Tag],
    ['expenses', Calculator],
    ['benefits', ThumbsUp],
  ],
  [
    ['body', CarFront],
    ['technical', Wrench],
  ],
  [
    ['accidents', TriangleAlert],
    ['legal', Shield],
    ['usage', Clock3],
  ],
  [['notes', MessageCircle]],
] as const;
const nav = [[['all', Layers]], ...sectionGroups] as const;
const overviewSections = sectionGroups.flat();
const explanations: Partial<Record<Section, string>> = {
  expenses: 'Оцените необходимые вложения в автомобиль',
  benefits: 'Оцените дополнительную ценность автомобиля для себя',
  body: 'Отметьте состояние отдельных деталей автомобиля',
  notes: 'Сохраните важную информацию об автомобиле в свободной форме',
};
const emptyMessages: Partial<Record<Section, [string, string, string]>> = {
  notes: [
    'Заметок пока нет',
    'Запишите важную информацию, которую хотите сохранить об автомобиле',
    'Добавить заметку',
  ],
  expenses: [
    'Расходов пока нет',
    'Добавьте предполагаемые расходы или заполните результаты осмотра',
    'Добавить расход',
  ],
  benefits: [
    'Преимуществ пока нет',
    'Добавьте значимые для вас особенности автомобиля или заполните результаты проверок',
    'Добавить преимущество',
  ],
  accidents: ['Событий пока нет', 'Укажите дату, повреждения и критичность ДТП', 'Добавить ДТП'],
  technical: [
    'Недостатков пока нет',
    'Добавьте недостатки, обнаруженные при проверке автомобиля',
    'Добавить недостаток',
  ],
};

function defaults(car: Car, target: Entry): Entry {
  if (target.item) return target;
  if (target.section === 'body') return { ...target, item: selectedPart(car, undefined).part_id };
  if (['legal', 'usage', 'technical', 'accidents'].includes(target.section))
    return { ...target, item: 'status' };
  return target;
}

function Card({
  record,
  busy,
  onOpen,
  onDelete,
  onToggle,
  overview = false,
}: {
  record: RecordRow;
  busy: boolean;
  onOpen: (entry: Entry) => void;
  onDelete?: () => void;
  onToggle?: () => void;
  overview?: boolean;
}) {
  const { entry, title, detail, source, sourceLabel, amount, included, change, severity } = record;
  return (
    <article className={`${styles.card} ${included === false ? styles.excluded : ''}`}>
      <div className={styles.cardText}>
        <button
          type="button"
          className={styles.cardTitle}
          disabled={busy}
          onClick={() => onOpen(entry)}
        >
          {title}
        </button>
        {change && (
          <div className={styles.overviewChange}>
            <del>{change.original}</del>
            <ArrowRight size={16} aria-hidden="true" />
            <strong>{change.saved}</strong>
          </div>
        )}
        {detail && <p className={styles.recordText}>{detail}</p>}
        {severity && <span className={styles.severityTag} data-severity={severity}>{severityLabels[severity]}</span>}
        {overview && source && sourceLabel && (
          <button
            type="button"
            className={styles.overviewSource}
            aria-label={'Источник: ' + sourceLabel}
            disabled={busy}
            onClick={() => onOpen(source)}
          >
            {sourceLabel}
          </button>
        )}
        {included === false && <p className={styles.muted}>Не учитывается</p>}
      </div>
      <div className={styles.cardActions}>
        {overview && amount === null ? (
          <span className={styles.muted}>{entry.section === 'expenses' ? 'Не оценено' : '—'}</span>
        ) : amount === null && entry.section === 'expenses' && included !== false ? (
          <button
            type="button"
            className={styles.textButton}
            onClick={() => onOpen(entry)}
            disabled={busy}
          >
            Указать стоимость
          </button>
        ) : (
          amount !== undefined && (
            <span className={amount && included !== false ? styles[entry.section] : undefined}>
              {amount === null ? '—' : rubles(amount)}
            </span>
          )
        )}
        {!overview && (
          <IconButton
            label={'Редактировать: ' + title}
            icon={<Pencil />}
            disabled={busy}
            onClick={() => onOpen(entry)}
          />
        )}
        {onToggle && (
          <button type="button" className={styles.textButton} disabled={busy} onClick={onToggle}>
            {included === false ? 'Учитывать' : 'Не учитывать'}
          </button>
        )}
        {onDelete && (
          <IconButton
            label={'Удалить: ' + title}
            icon={<Trash2 />}
            disabled={busy}
            onClick={onDelete}
          />
        )}
      </div>
    </article>
  );
}

function RecordsOverview({
  car,
  busy,
  collapsed,
  setCollapsed,
  onOpen,
}: {
  car: Car;
  busy: boolean;
  collapsed: ReadonlySet<Section>;
  setCollapsed: (sections: ReadonlySet<Section>) => void;
  onOpen: (entry: Entry) => void;
}) {
  const id = useId();
  const groups = overviewSections
    .map(([name, Icon]) => ({ name, Icon, records: overviewRows(car, name) }))
    .filter(({ records }) => records.length > 0);

  if (!groups.length) {
    return (
      <div className={styles.overviewEmpty}>
        <Layers size={24} aria-hidden="true" />
        <h2>Добавьте информацию об автомобиле</h2>
        <p>
          Выберите нужный раздел в меню слева, чтобы уточнить характеристики, внести результаты
          проверки или рассчитать расходы
        </p>
      </div>
    );
  }

  const allCollapsed = groups.every(({ name }) => collapsed.has(name));
  return (
    <div className={styles.overview}>
      <h2>Все записи</h2>
      <div className={styles.overviewIntro}>
        <p>Вся сохранённая информация об автомобиле</p>
        <button
          type="button"
          className={styles.textButton}
          disabled={busy}
          onClick={() => setCollapsed(new Set(allCollapsed ? [] : groups.map(({ name }) => name)))}
        >
          {allCollapsed ? 'Развернуть всё' : 'Свернуть всё'}
        </button>
      </div>
      <div className={styles.overviewGroups}>
        {groups.map(({ name, Icon, records }) => {
          const expanded = !collapsed.has(name);
          const panelId = id + '-' + name;
          const summary =
            name === 'negotiation' && expanded ? { caption: '' } : overviewSummary(car, name);
          const { caption, amount } = summary;
          return (
            <section key={name} className={styles.overviewGroup}>
              <h3>
                <button
                  type="button"
                  className={styles.overviewHeader}
                  aria-expanded={expanded}
                  aria-controls={panelId}
                  disabled={busy}
                  onClick={() => {
                    const next = new Set(collapsed);
                    if (expanded) next.add(name);
                    else next.delete(name);
                    setCollapsed(next);
                  }}
                >
                  <span className={`${styles.overviewTitle} ${styles[name] ?? ''}`}>
                    <Icon size={18} aria-hidden="true" />
                    {sectionNames[name]}
                  </span>{' '}
                  <span className={styles.overviewSummary}>
                    {caption}
                    {amount !== undefined && (
                      <>
                        {' '}
                        <strong className={styles[name]}>{rubles(amount)}</strong>
                      </>
                    )}
                  </span>
                  <ChevronDown size={16} aria-hidden="true" className={styles.overviewChevron} />
                </button>
              </h3>
              <div id={panelId} className={styles.overviewPanel} hidden={!expanded}>
                {expanded &&
                  records.map((record) =>
                    name === 'negotiation' ? (
                      <button
                        className={styles.negotiationRecord}
                        key={record.entry.item}
                        type="button"
                        disabled={busy}
                        onClick={() => onOpen(record.entry)}
                      >
                        <span>
                          {record.title} {record.detail && <small>{record.detail}</small>}
                        </span>{' '}
                        {record.amount != null && <strong>{rubles(record.amount)}</strong>}
                      </button>
                    ) : (
                      <Card
                        key={record.entry.item}
                        record={record}
                        busy={busy}
                        onOpen={onOpen}
                        overview
                      />
                    ),
                  )}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}

function Summary({ car, expense }: { car: Car; expense: boolean }) {
  const { economy } = car;
  return (
    <div className={styles.summary}>
      <div>
        <p>{expense ? 'Учтённые расходы' : 'Общая оценённая ценность преимуществ'}</p>
        <strong className={styles[expense ? 'expenses' : 'benefits']}>
          {rubles(expense ? economy.expenses_total : economy.benefits_total)}
        </strong>
      </div>
      <div>
        {expense ? (
          <p>{economy.included_expense_count - economy.unpriced_expense_count} с оценкой</p>
        ) : (
          <p>
            {economy.included_benefit_count}{' '}
            {plural(
              economy.included_benefit_count,
              'учитываемое преимущество',
              'учитываемых преимущества',
              'учитываемых преимуществ',
            )}
          </p>
        )}
        {expense && economy.unpriced_expense_count > 0 && (
          <p className={styles.muted}>{economy.unpriced_expense_count} без стоимости</p>
        )}
      </div>
    </div>
  );
}

export function RecordsDialog({
  car,
  initial,
  flow,
  close,
  onSectionOpen,
}: {
  car: Car;
  initial: Entry;
  flow: WriteFlow;
  close: () => void;
  onSectionOpen?: (section: Section) => void;
}) {
  const [target, setTarget] = useState(() => defaults(car, initial));
  const [dirty, setDirty] = useState(false);
  const [version, setVersion] = useState(0);
  const [collapsedOverview, setCollapsedOverview] = useState<ReadonlySet<Section>>(() => new Set());
  const guard = useLeave(dirty, flow.pending);
  const surface = useRef<HTMLDivElement>(null);
  const partSelect = useRef<HTMLSelectElement>(null);
  const returnToPartSelect = useRef(false);
  const baseRevision = useRef(car.revision);
  const deleting = useRef(false);
  const { section, item } = target;
  const categoryField =
    (section === 'legal' || section === 'usage') && item?.startsWith('cat_') ? item : undefined;
  const persistentForm =
    section === 'body' ||
    section === 'legal' ||
    section === 'usage' ||
    section === 'negotiation' ||
    item === 'status';
  useLayoutEffect(() => {
    if (surface.current) surface.current.scrollTop = 0;
  }, [section]);
  useLayoutEffect(() => {
    if (returnToPartSelect.current) {
      partSelect.current?.focus({ preventScroll: true });
      returnToPartSelect.current = false;
    }
  }, [item, version]);

  function move(next: Entry, focusPartSelect = false) {
    const destination = defaults(car, next);
    if (destination.section === section && destination.item === item) return;
    guard.leave(() => {
      flow.clear();
      baseRevision.current = car.revision;
      returnToPartSelect.current = focusPartSelect;
      setDirty(false);
      if (destination.section !== section) onSectionOpen?.(destination.section);
      setTarget(destination);
    });
  }

  function cancel() {
    flow.clear();
    setDirty(false);
    if (persistentForm) {
      returnToPartSelect.current = section === 'body';
      setVersion((previous) => previous + 1);
      return;
    }
    setTarget({ section });
    requestAnimationFrame(() =>
      surface.current?.querySelector<HTMLElement>('[data-record-trigger]')?.focus(),
    );
  }

  function save(command: Command, removing = false) {
    deleting.current = removing;
    if (
      removing ||
      flow.error?.code === 'revision_conflict' ||
      flow.error?.code === 'replay_invalidated'
    )
      baseRevision.current = car.revision;
    void flow.submit(command, baseRevision.current, (result) => {
      baseRevision.current = result?.revision ?? car.revision;
      setDirty(false);
      if (persistentForm) {
        returnToPartSelect.current = section === 'body';
        setVersion((previous) => previous + 1);
      } else {
        setTarget({ section });
        requestAnimationFrame(() =>
          surface.current?.querySelector<HTMLElement>('[data-record-trigger]')?.focus(),
        );
      }
    });
  }

  function immediate(command: Command, remove = false, onSaved?: () => void) {
    guard.leave(() => {
      if (dirty) {
        flow.clear();
        setVersion((previous) => previous + 1);
      }
      deleting.current = remove;
      void flow.submit(command, car.revision, (result) => {
        baseRevision.current = result?.revision ?? car.revision;
        onSaved?.();
      });
    });
  }

  const part = section === 'body' ? selectedPart(car, item) : undefined;
  const sectionRows = rows(car, section);
  const related = sectionRows.find((record) => record.entry.item === item);
  const source = related?.source;
  const spec = formFor(car, target);
  const form: ReactNode = spec && (
    <RecordForm
      key={section + ':' + item + ':' + version}
      spec={spec}
      busy={flow.pending}
      awaitingConfirmation={!!flow.plan}
      onDirty={setDirty}
      onSave={save}
      onCancel={cancel}
      leading={
        part ? (
          <Select
            ref={partSelect}
            label="Деталь кузова"
            value={part.part_id}
            onChange={(event) => move({ section: 'body', item: event.target.value }, true)}
          >
            {car.body_parts.map((value) => (
              <option value={value.part_id} key={value.part_id}>
                {partNames[value.part_id]}
              </option>
            ))}
          </Select>
        ) : (
          source && (
            <div>
              <button type="button" className={styles.textButton} onClick={() => move(source)}>
                Источник · {related?.sourceLabel}
              </button>
            </div>
          )
        )
      }
      focus={section !== 'body' || initial.item === item}
      focusField={categoryField}
      reveal={section !== 'body' && item !== 'status'}
    />
  );
  const statusSection = section === 'accidents' || section === 'technical' ? section : undefined;
  const hasStatusRecords = statusSection === 'accidents' ? car.accidents.length > 0 : car.defects.length > 0;
  const status = statusSection === 'accidents' ? car.accident_status : car.technical_status;
  const empty = emptyMessages[section];
  function chooseStatus(value: Status) {
    if (!statusSection || busy || value === status) return;
    if (value === 'found') {
      move({ section: statusSection, item: 'new' });
      return;
    }
    immediate({
      route: statusSection === 'accidents' ? '/api/cars/{car_id}/accident-status' : '/api/cars/{car_id}/technical-status',
      method: 'put', params: { car_id: car.id }, body: { status: value },
    }, false, () => {
      setDirty(false);
      setTarget({ section: statusSection });
    });
  }
  const title =
    section === 'overrides'
      ? 'Уточнение характеристик'
      : section === 'technical'
        ? 'Техническое состояние'
        : sectionNames[section];
  const busy = flow.pending || !!flow.plan;
  const priceError =
    section === 'negotiation'
      ? flow.error?.details?.field_errors?.find(({ field }) => field === 'negotiated_price')
      : undefined;

  function editorFor(records: RecordRow[]) {
    return records.map((record) => {
      const currentItem = record.entry.item;
      const remove = record.canDelete && deleteRecord(car, record.entry);
      const toggle =
        record.source && (section === 'expenses' || section === 'benefits')
          ? () =>
              immediate({
                route:
                  section === 'expenses'
                    ? '/api/cars/{car_id}/expenses/{item_id}/inclusion'
                    : '/api/cars/{car_id}/benefits/{item_id}/inclusion',
                method: 'put',
                params: { car_id: car.id, item_id: currentItem },
                body: { included: !record.included },
              })
          : undefined;
      return (
        <div className={styles.rowEditor} key={currentItem}>
          <Card
            record={record}
            busy={busy}
            onOpen={move}
            onToggle={toggle}
            onDelete={remove ? () => immediate(remove, true) : undefined}
          />
          {item === currentItem && item !== 'status' && form}
        </div>
      );
    });
  }

  function addAction(label: string) {
    return (
      <Button
        data-record-trigger
        variant="outline"
        icon={<Plus />}
        disabled={busy}
        onClick={() => move({ section, item: 'new' })}
      >
        {label}
      </Button>
    );
  }

  return (
    <>
      <CarModal
        car={car}
        wide
        closeDisabled={busy}
        onClose={() =>
          guard.leave(() => {
            flow.clear();
            close();
          })
        }
      >
        <div
          className={[styles.split, section === 'negotiation' && styles.negotiationSplit]
            .filter(Boolean)
            .join(' ')}
        >
          <nav className={styles.navigation} aria-label="Разделы записей">
            {nav.map((group) => (
              <div key={group[0][0]}>
                {group.map(([name, Icon]) => (
                  <button
                    key={name}
                    type="button"
                    className={styles[name]}
                    aria-current={section === name ? 'page' : undefined}
                    disabled={busy}
                    onClick={() => move({ section: name })}
                  >
                    <Icon size={18} aria-hidden="true" />
                    {sectionNames[name]}
                  </button>
                ))}
              </div>
            ))}
          </nav>
          <div
            className={`${styles.surface} ${section === 'all' ? styles.overviewSurface : ''}`}
            ref={surface}
          >
            <div className={styles.section}>
              {section !== 'all' && <h2>{title}</h2>}
              {explanations[section] && <p className={styles.muted}>{explanations[section]}</p>}
              {flow.error && !flow.plan && !priceError && (
                <Alert role="alert" tone="error" title={saveError(flow.error, deleting.current)} />
              )}

              {section === 'all' && (
                <RecordsOverview
                  car={car}
                  busy={busy}
                  collapsed={collapsedOverview}
                  setCollapsed={setCollapsedOverview}
                  onOpen={(entry) => move(entry, entry.section === 'body')}
                />
              )}

              {section === 'overrides' && (
                <>
                  <Select
                    data-record-trigger
                    label="Характеристика"
                    value={item ?? ''}
                    disabled={busy}
                    onChange={(event) => move({ section, item: event.target.value || undefined })}
                  >
                    <option value="">Выберите характеристику</option>
                    {Object.entries(fieldNames).map(([field, label]) => (
                      <option key={field} value={field}>
                        {label}
                      </option>
                    ))}
                  </Select>
                  {form}
                  {sectionRows.length > 0 && (
                    <div className={styles.group}>
                      {sectionRows.map((record) => (
                        <Card
                          key={record.entry.item}
                          record={record}
                          busy={busy}
                          onOpen={move}
                          onDelete={() => {
                            const command = deleteRecord(car, record.entry);
                            if (command) immediate(command, true);
                          }}
                        />
                      ))}
                    </div>
                  )}
                </>
              )}

              {part && (
                <>
                  <div className={styles.bodyGrid}>
                    <div>
                      <div className={styles.bodyCanvas}>
                        <span>Передняя часть</span>
                        <BodyDiagram
                          parts={car.body_parts}
                          selected={part.part_id}
                          onSelect={(id) => move({ section, item: id })}
                        />
                        <div className={styles.bodySides}>
                          <span>Левая сторона</span>
                          <span>Правая сторона</span>
                        </div>
                        <span>Задняя часть</span>
                      </div>
                    </div>
                    {form}
                  </div>
                  <div className={styles.summary}>
                    <div>
                      <h3>Сводка по кузову</h3>
                      <p className={styles.muted}>
                        Проверено {car.body_summary.checked_count} из 13
                        {car.body_summary.all_clear
                          ? ' · Без замечаний'
                          : car.body_summary.checked_count > 0 &&
                              car.body_summary.checked_count < 13
                            ? ' · Частичный осмотр'
                            : ''}
                      </p>
                      <div className={styles.bodyMetrics}>
                        <span>
                          <strong className={styles.paintedMetric}>
                            {car.body_summary.painted_count}
                          </strong>{' '}
                          Окрашено
                        </span>
                        <span>
                          <strong className={styles.replacedMetric}>
                            {car.body_summary.replaced_count}
                          </strong>{' '}
                          Заменено
                        </span>
                        <span>
                          <strong className={styles.repairMetric}>
                            {car.body_summary.repair_count}
                          </strong>{' '}
                          Требует ремонта / покраски
                        </span>
                        <span>
                          <strong className={styles.replacementMetric}>
                            {car.body_summary.replacement_required_count}
                          </strong>{' '}
                          Требует замены
                        </span>
                      </div>
                    </div>
                  </div>
                </>
              )}

              {(section === 'legal' || section === 'usage') && form}

              {statusSection && (
                <>
                  <fieldset className={`${styles.choices} ${styles.statusChoices}`} disabled={busy || item === 'new'}>
                    <legend>{statusSection === 'accidents' ? 'Сведения об авариях' : 'Сведения о технических недостатках'}</legend>
                    {checks.map((value) => (
                      <Radio
                        key={value}
                        name="inspection-status"
                        data-record-trigger={value === 'found' && !hasStatusRecords ? '' : undefined}
                        value={value}
                        label={statusLabels[statusSection][value]}
                        checked={value === status}
                        onChange={() => chooseStatus(value)}
                      />
                    ))}
                  </fieldset>
                  {!hasStatusRecords && item !== 'new' && (
                    <div className={styles.summary}>
                      <strong>{statusSection === 'accidents' ? 'ДТП пока не добавлены' : 'Недостатки пока не добавлены'}</strong>
                    </div>
                  )}
                  {editorFor(sectionRows.filter((record) => record.entry.item !== 'status'))}
                </>
              )}

              {section === 'negotiation' && (
                <NegotiationPanel
                  key={version}
                  car={car}
                  busy={busy}
                  focus={item}
                  serverFieldError={priceError?.reason}
                  onEdit={() => {
                    if (priceError) flow.clear();
                  }}
                  onDirty={setDirty}
                  onSave={save}
                  onCancel={cancel}
                  onOpen={move}
                />
              )}

              {(section === 'expenses' || section === 'benefits') && (
                <>
                  <Summary car={car} expense={section === 'expenses'} />
                  {sectionRows.some((record) => record.source) && (
                    <section className={styles.group}>
                      <h3>
                        {section === 'expenses'
                          ? 'Расходы по результатам осмотра'
                          : 'Преимущества по результатам проверки'}
                      </h3>
                      {section === 'expenses' && (
                        <p className={styles.muted}>
                          Подтягиваются из технического состояния и состояния кузова.
                        </p>
                      )}
                      {editorFor(sectionRows.filter((record) => !!record.source))}
                    </section>
                  )}
                  {sectionRows.some((record) => !record.source) && (
                    <section className={styles.group}>
                      <h3>
                        {section === 'expenses'
                          ? 'Дополнительные расходы'
                          : 'Дополнительные преимущества'}
                      </h3>
                      {editorFor(sectionRows.filter((record) => !record.source))}
                    </section>
                  )}
                </>
              )}

              {section === 'notes' && editorFor(sectionRows)}
              {item === 'new' && form}
              {empty &&
                (!statusSection || hasStatusRecords) &&
                item !== 'new' &&
                (sectionRows.some((record) => record.entry.item !== 'status') ? (
                  <div>{addAction(empty[2])}</div>
                ) : (
                  <div className={styles.empty}>
                    <h3>{empty[0]}</h3>
                    <p>{empty[1]}</p>
                    {addAction(empty[2])}
                  </div>
                ))}
            </div>
          </div>
        </div>
      </CarModal>
      {guard.dialog}
    </>
  );
}
