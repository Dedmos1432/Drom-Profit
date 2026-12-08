import { ExternalLink, FileText, Pencil, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { ComponentProps, ReactNode } from 'react';
import type { Car, Command } from '@/entities/comparison/contract';
import { carName, carPlace, externalUrl, rubles } from '@/entities/comparison/presentation';
import { saveError } from '@/entities/comparison/useWrite';
import type { WriteFlow } from '@/entities/comparison/useWrite';
import type { DisplayConfirmation } from '@/shared/api/client';
import { VehiclePhoto } from '@/entities/vehicle/VehiclePhoto';
import { Alert, Button, IconButton, Modal } from '@/shared/ui';
import { confirmationLosses, lossTitle } from './confirmation-losses';
import { reportForm, statusLabels } from './forms';
import { RecordForm } from './RecordForm';
import styles from './Records.module.css';

export function OutLink({ href, children, ...props }: ComponentProps<'a'> & { href: string }) {
  const safe = externalUrl(href);
  return safe ? (
    <a {...props} href={safe} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  ) : (
    <span>{children}</span>
  );
}

export function CarModal({
  car,
  children,
  wide = false,
  description = false,
  ...props
}: {
  car: Car;
  children: ReactNode;
  onClose: () => void;
  closeDisabled?: boolean;
  wide?: boolean;
  description?: boolean;
}) {
  const className = wide
    ? styles.workspace
    : description
      ? styles.descriptionDialog
      : styles.reportDialog;
  return (
    <Modal
      open
      {...props}
      title={carName(car)}
      className={className}
      contentClassName={styles.carModal}
      leading={<VehiclePhoto value={car.listing.image_url} className={styles.dialogPhoto} />}
      subtitle={<p className={styles.muted}>{carPlace(car)}</p>}
    >
      {children}
    </Modal>
  );
}

export function DescriptionDialog({ car, close }: { car: Car; close: () => void }) {
  return (
    <CarModal car={car} onClose={close} description>
      <div className={styles.descriptionBody}>
        <h2>Описание объявления</h2>
        <p className={styles.muted}>Оригинальный текст продавца</p>
        <div className={styles.descriptionText} tabIndex={0}>
          {car.listing.description}
        </div>
        <OutLink href={car.listing.listing_url} className={styles.primaryLink}>
          Открыть объявление <ExternalLink size={16} aria-hidden="true" />
        </OutLink>
      </div>
    </CarModal>
  );
}

export function useLeave(dirty: boolean, busy: boolean) {
  const [action, setAction] = useState<(() => void) | null>(null);
  useEffect(() => {
    if (!dirty) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => window.removeEventListener('beforeunload', beforeUnload);
  }, [dirty]);
  return {
    leave(next: () => void) {
      if (busy) return;
      if (dirty) setAction(() => next);
      else next();
    },
    dialog: action && (
      <DirtyDialog
        keep={() => setAction(null)}
        discard={() => {
          setAction(null);
          action();
        }}
      />
    ),
  };
}

function DirtyDialog({ keep, discard }: { keep: () => void; discard: () => void }) {
  const focus = useRef<HTMLButtonElement>(null);
  return (
    <Modal
      open
      onClose={keep}
      initialFocus={focus}
      title="Есть несохранённые изменения"
      className={styles.confirmDialog}
      description="Если вы продолжите, внесённые изменения не будут сохранены"
    >
      <div className={styles.actions}>
        <Button ref={focus} onClick={keep}>
          Продолжить редактирование
        </Button>
        <Button variant="outline" className={styles.dangerOutline} onClick={discard}>
          Не сохранять
        </Button>
      </div>
    </Modal>
  );
}

function nextInspectionStatus(command: Command | undefined) {
  switch (command?.route) {
    case '/api/cars/{car_id}/accident-status':
      return statusLabels.accidents[command.body.status];
    case '/api/cars/{car_id}/technical-status':
      return statusLabels.technical[command.body.status];
    case '/api/cars/{car_id}/legal':
      return statusLabels.legal[command.body.status];
    case '/api/cars/{car_id}/usage':
      return statusLabels.usage[command.body.status];
  }
}

function lossAmount(item: DisplayConfirmation['items'][number]) {
  if (item.amount !== null) return rubles(item.amount);
  if (item.kind === 'expense') return 'Без суммы';
  if (item.kind === 'benefit') return 'Без оценки';
}

export function OperationDialog({ flow, car }: { flow: WriteFlow; car?: Car }) {
  const focus = useRef<HTMLButtonElement>(null);
  const plan = flow.plan;
  if (!plan) return null;
  const remove = flow.command?.route === '/api/cars/{car_id}';
  const status = nextInspectionStatus(flow.command);
  const title = remove
    ? 'Удалить автомобиль?'
    : status
      ? 'Изменить результат проверки?'
      : 'Подтвердите изменение';
  return (
    <Modal
      open
      onClose={flow.clear}
      initialFocus={focus}
      closeDisabled={flow.pending}
      className={remove ? styles.removeDialog : styles.confirmDialog}
      title={title}
    >
      {remove ? (
        <>
          {car && (
            <div>
              <h3>{carName(car)}</h3>
              <span className={styles.muted}>{carPlace(car)}</span>
            </div>
          )}
          <p>
            Автомобиль и вся внесённая вами информация о нём будут удалены из сравнения.
            Восстановить эти данные не получится.
          </p>
        </>
      ) : (
        <>
          {status && (
            <p>
              Новый результат <strong>{status}</strong>
            </p>
          )}
          <p>Будут удалены связанные сведения:</p>
          <ul className={styles.losses} tabIndex={0} aria-label="Последствия изменения">
            {confirmationLosses(plan, car).map(({ item, related }) => (
              <li key={item.kind + ':' + item.key}>
                <strong>{lossTitle(item)}</strong>
                {lossAmount(item) && (
                  <p className={styles.muted}>
                    {item.kind === 'expense'
                      ? 'Расход · '
                      : item.kind === 'benefit'
                        ? 'Преимущество · '
                        : ''}
                    {lossAmount(item)}
                    {item.included === false ? ' · Не учитывается' : ''}
                  </p>
                )}
                {related.length > 0 && (
                  <ul className={styles.relatedLosses}>
                    {related.map((loss) => (
                      <li key={loss.kind + ':' + loss.key}>
                        {loss.kind === 'expense' ? 'Связанный расход' : lossTitle(loss)}
                        {' · '}
                        {lossAmount(loss)}
                        {loss.included === false ? ' · Не учитывается' : ''}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
          {plan.after_total !== null && plan.after_total !== plan.before_total && (
            <p>
              Итоговая стоимость изменится с {rubles(plan.before_total)} до{' '}
              {rubles(plan.after_total)}
            </p>
          )}
        </>
      )}
      {flow.error && (
        <Alert
          role="alert"
          tone="error"
          title={
            remove ? 'Не удалось удалить автомобиль. Попробуйте ещё раз' : saveError(flow.error)
          }
        />
      )}
      <div className={styles.actions}>
        <Button variant="secondary" ref={focus} disabled={flow.pending} onClick={flow.clear}>
          Отмена
        </Button>
        <Button variant="danger" loading={flow.pending} onClick={() => void flow.confirm()}>
          {flow.pending
            ? 'Выполняем…'
            : remove
              ? 'Удалить'
              : status
                ? 'Изменить статус'
                : 'Подтвердить'}
        </Button>
      </div>
    </Modal>
  );
}

export function ReportDialog({
  car,
  flow,
  close,
}: {
  car: Car;
  flow: WriteFlow;
  close: () => void;
}) {
  const [editing, setEditing] = useState(!car.report_url);
  const [dirty, setDirty] = useState(false);
  const guard = useLeave(dirty, flow.pending);
  const revision = useRef(car.revision);
  const deleting = useRef(false);
  function closeDialog() {
    flow.clear();
    close();
  }
  return (
    <>
      <CarModal car={car} onClose={() => guard.leave(closeDialog)} closeDisabled={flow.pending}>
        <div className={styles.reportBody}>
          <h2>Отчёт об истории автомобиля</h2>
          {flow.error && (
            <Alert role="alert" tone="error" title={saveError(flow.error, deleting.current)} />
          )}
          {editing || !car.report_url ? (
            <RecordForm
              spec={reportForm(car)}
              busy={flow.pending}
              onDirty={setDirty}
              onCancel={() => {
                flow.clear();
                if (car.report_url) setEditing(false);
                else close();
              }}
              onSave={(command) => {
                deleting.current = false;
                if (flow.error?.code === 'revision_conflict') revision.current = car.revision;
                void flow.submit(command, revision.current, closeDialog);
              }}
            />
          ) : (
            <>
              <div className={styles.reportCard}>
                <FileText size={18} aria-hidden="true" />
                <div className={styles.reportUrl}>
                  <strong>Ссылка на отчёт</strong>
                  <p className={styles.muted} title={car.report_url}>
                    {car.report_url}
                  </p>
                </div>
                <IconButton
                  label="Редактировать ссылку"
                  icon={<Pencil />}
                  disabled={flow.pending}
                  onClick={() => {
                    flow.clear();
                    revision.current = car.revision;
                    setEditing(true);
                  }}
                />
                <IconButton
                  label="Удалить ссылку"
                  icon={<Trash2 />}
                  disabled={flow.pending}
                  onClick={() => {
                    deleting.current = true;
                    void flow.submit(
                      {
                        route: '/api/cars/{car_id}/report',
                        method: 'delete',
                        params: { car_id: car.id },
                      },
                      car.revision,
                      (result) => {
                        revision.current = result?.revision ?? car.revision;
                        setEditing(true);
                      },
                    );
                  }}
                />
              </div>
              <OutLink href={car.report_url} className={styles.primaryLink}>
                Открыть отчёт <ExternalLink size={16} aria-hidden="true" />
              </OutLink>
            </>
          )}
        </div>
      </CarModal>
      {guard.dialog}
    </>
  );
}
