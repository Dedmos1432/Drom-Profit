import { CarFront } from 'lucide-react';
import { useRef, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import type { Car } from '@/entities/comparison/contract';
import { carName, carPlace } from '@/entities/comparison/presentation';
import type { Entry } from '@/entities/comparison/presentation';
import { useCars } from '@/entities/comparison/useCars';
import { useSession } from '@/entities/session/SessionBoundary';
import { importError, saveError, useWrite } from '@/entities/comparison/useWrite';
import { Alert, Button, ErrorState, Input, Modal, Spinner } from '@/shared/ui';
import { ComparisonTable } from '@/widgets/comparison-table/ComparisonTable';
import {
  DescriptionDialog,
  OperationDialog,
  ReportDialog,
} from '@/widgets/car-records/RecordDialogs';
import { RecordsDialog } from '@/widgets/car-records/RecordsDialog';
import styles from './ComparisonPage.module.css';

type Target = Entry | 'description' | 'report' | 'remove';

export default function ComparisonPage() {
  const query = useCars();
  const cars = query.data ?? [];
  const { analytics } = useSession();
  const importer = useWrite(query.write, query.refresh, analytics.submitted);
  const writer = useWrite(query.write, query.refresh);
  const { control, handleSubmit, reset } = useForm({ defaultValues: { url: '' } });
  const [dialog, setDialog] = useState<{ id: string; target: Target }>();
  const [announcement, setAnnouncement] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);
  const startedImport = useRef(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const car = cars.find((entry) => entry.id === dialog?.id);
  const target = dialog?.target;

  function close() {
    writer.clear();
    setDialog(undefined);
    if (target === 'report' && car) {
      requestAnimationFrame(() => {
        if (document.activeElement !== document.body) return;
        const label = 'Управлять ссылкой на отчёт · ' + carName(car);
        const button = Array.from(scrollRef.current?.querySelectorAll('button') ?? []).find(
          (action) => action.getAttribute('aria-label') === label,
        );
        (button ?? inputRef.current)?.focus({ preventScroll: true });
      });
    }
  }

  function deleteCar(selected: Car) {
    void writer.submit(
      {
        route: '/api/cars/{car_id}',
        method: 'delete',
        params: { car_id: selected.id },
      },
      selected.revision,
      () => {
        setAnnouncement('Автомобиль удалён: ' + carName(selected));
        close();
        requestAnimationFrame(() => inputRef.current?.focus({ preventScroll: true }));
      },
    );
  }

  function open(selected: Car, target: Target) {
    if (writer.pending || writer.plan) return;
    writer.clear();
    setDialog({ id: selected.id, target });
    if (target === 'remove') deleteCar(selected);
    else if (target === 'report') analytics.open('history_report');
    else if (target === 'description') analytics.open('description');
    else analytics.open(target.section === 'all' ? 'all_records' : target.section);
  }

  function openImport() {
    if (!startedImport.current) analytics.open('add_car');
    startedImport.current = true;
  }

  const invalidLink =
    importer.error?.code === 'invalid_url' || importer.error?.code === 'unsupported_source';
  const hasCars = cars.length > 0;
  const empty = !hasCars && !query.isPending && !query.isError;
  return (
    <section className={styles.page}>
      <header className={hasCars ? styles.compact : styles.pageHeader}>
        <h1>Сравнение автомобилей</h1>
        {!hasCars && (
          <p className={styles.intro}>
            Добавляйте автомобили по ссылке и сравнивайте их с учётом состояния и необходимых
            вложений
          </p>
        )}
        <form
          className={styles.import}
          noValidate
          onSubmit={(event) => {
            void handleSubmit(({ url }) => {
              if (!url.trim()) return;
              openImport();
              startedImport.current = false;
              void importer.submit(
                { route: '/api/cars/import', method: 'post', body: { url: url.trim() } },
                undefined,
                (result) => {
                  if (!result) return;
                  reset();
                  setAnnouncement(carName(result) + ' добавлен в сравнение');
                  requestAnimationFrame(() => {
                    const scroll = scrollRef.current;
                    const column = Array.from(
                      scroll?.querySelectorAll<HTMLElement>('[data-car-id]') ?? [],
                    ).find((header) => header.dataset.carId === result.id);
                    if (!scroll || !column) return;
                    const viewport = scroll.getBoundingClientRect();
                    const bounds = column.getBoundingClientRect();
                    if (bounds.right > viewport.right)
                      scroll.scrollLeft += bounds.right - viewport.right;
                    if (!document.querySelector('dialog[open]'))
                      inputRef.current?.focus({ preventScroll: true });
                  });
                },
              );
            })(event);
          }}
        >
          <Controller
            name="url"
            control={control}
            render={({ field }) => (
              <div className={styles.importFields}>
                <Input
                  name={field.name}
                  value={field.value}
                  onBlur={field.onBlur}
                  ref={(control) => {
                    field.ref(control);
                    inputRef.current = control;
                  }}
                  onClick={openImport}
                  onChange={(event) => {
                    openImport();
                    importer.clear();
                    field.onChange(event);
                  }}
                  disabled={importer.pending}
                  type="url"
                  maxLength={2048}
                  label="Ссылка на объявление"
                  placeholder="https://auto.drom.ru/..."
                  aria-invalid={invalidLink}
                  aria-describedby={importer.error ? 'import-error' : undefined}
                />
                <Button
                  type="submit"
                  className={styles.addButton}
                  loading={importer.pending}
                  disabled={
                    !field.value.trim() || query.isPending || (query.isError && !query.data)
                  }
                >
                  {importer.pending ? 'Добавляем…' : 'Добавить'}
                </Button>
              </div>
            )}
          />
          {importer.error && (
            <Alert
              className={styles.importError}
              id="import-error"
              tone="error"
              role="alert"
              title={importError(importer.error)}
            />
          )}
          {importer.pending && !empty && (
            <p className={styles.importStatus} role="status">
              Получаем данные объявления
            </p>
          )}
        </form>
      </header>

      <div className={styles.srOnly} role="status">
        {announcement}
      </div>
      {query.isPending && <Spinner label="Загружаем сравнение…" />}
      {query.isError && (
        <ErrorState
          title="Не удалось загрузить список автомобилей"
          action={
            <Button loading={query.isFetching} onClick={() => void query.refetch()}>
              Повторить
            </Button>
          }
        />
      )}
      {empty && (
        <div className={styles.empty} role={importer.pending ? 'status' : undefined}>
          {importer.pending ? (
            <>
              <Spinner label="Получаем данные объявления" />
              <h2>Добавляем первый автомобиль</h2>
            </>
          ) : (
            <>
              <CarFront size={28} aria-hidden="true" />
              <h2>Добавьте первый автомобиль</h2>
              <p>Вставьте ссылку на объявление Дрома, чтобы начать сравнение</p>
            </>
          )}
        </div>
      )}
      {hasCars && <ComparisonTable cars={cars} open={open} scrollRef={scrollRef} onEconomyOpen={() => analytics.open('economy')} />}

      {!car && target && writer.error?.code === 'replay_invalidated' && (
        <Alert role="alert" tone="error" title={saveError(writer.error)} />
      )}
      {car && target === 'description' && <DescriptionDialog car={car} close={close} />}
      {car && target === 'report' && <ReportDialog car={car} flow={writer} close={close} />}
      {car && target && typeof target !== 'string' && (
        <RecordsDialog car={car} initial={target} flow={writer} close={close}
          onSectionOpen={(section) => analytics.open(section === 'all' ? 'all_records' : section)} />
      )}
      {car && target === 'remove' && writer.error && !writer.plan && (
        <Modal
          open
          onClose={close}
          closeDisabled={writer.pending}
          title="Удалить автомобиль?"
          className={styles.removeError}
        >
          <h3>{carName(car)}</h3>
          <p>{carPlace(car)}</p>
          <Alert
            role="alert"
            tone="error"
            title={
              writer.error.code === 'revision_conflict'
                ? 'Данные автомобиля изменились. Проверьте обновлённые сведения и повторите действие.'
                : 'Не удалось удалить автомобиль. Попробуйте ещё раз'
            }
          />
          <div className={styles.retryActions}>
            <Button variant="secondary" disabled={writer.pending} onClick={close}>
              Отмена
            </Button>
            <Button variant="danger" loading={writer.pending} onClick={() => deleteCar(car)}>
              Повторить
            </Button>
          </div>
        </Modal>
      )}
      {writer.plan && <OperationDialog flow={writer} car={car} />}
      {target === 'remove' && writer.pending && !writer.plan && (
        <span className={styles.srOnly} role="status">
          Проверяем последствия удаления автомобиля
        </span>
      )}
    </section>
  );
}
