import { useRef, useState } from 'react';
import type { DisplayConfirmation } from '@/shared/api/client';
import { ApiError } from '@/shared/api/client';
import { attempt } from './contract';
import type { Attempt, Car, Command } from './contract';

const replayMs = 24 * 60 * 60 * 1000;
const uncertain = (error: ApiError) =>
  error.kind !== 'http' || error.code === 'operation_in_progress' || (error.status ?? 0) >= 500;
type Completion = (result: Car | undefined) => void;

export function useWrite(
  write: (request: Attempt) => Promise<Car | undefined>,
  refresh: () => Promise<unknown>,
  onNewAttempt?: (key: string) => void,
) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError>();
  const [plan, setPlan] = useState<DisplayConfirmation>();
  const active = useRef(false);
  const retry = useRef<Attempt | undefined>(undefined);
  const confirmation = useRef<{ request: Attempt; done: Completion } | undefined>(undefined);

  function clear() {
    setError(undefined);
    setPlan(undefined);
    confirmation.current = undefined;
    retry.current = undefined;
  }

  async function run(request: Attempt, done: Completion) {
    if (active.current) return;
    active.current = true;
    setPending(true);
    setError(undefined);
    let result: Car | undefined;
    try {
      if (Date.now() - request.startedAt >= replayMs) {
        retry.current = undefined;
        setPlan(undefined);
        confirmation.current = undefined;
        await refresh();
        setError(
          new ApiError(
            'http',
            'replay_expired',
            'Срок повтора истёк. Проверьте обновлённые данные.',
          ),
        );
        return;
      }
      result = await write(request);
    } catch (cause) {
      const problem =
        cause instanceof ApiError
          ? cause
          : new ApiError('network', 'network_error', 'Проверьте соединение.');
      if (problem.code === 'confirmation_required' && problem.details?.confirmation) {
        confirmation.current = { request, done };
        setPlan(problem.details.confirmation);
        retry.current = undefined;
      } else {
        retry.current = uncertain(problem) ? request : undefined;
        if (problem.code === 'revision_conflict' || problem.code === 'replay_invalidated') {
          setPlan(undefined);
          confirmation.current = undefined;
          try {
            await refresh();
          } catch {
            /* The form remains available for a later retry. */
          }
        }
        setError(problem);
      }
      return;
    } finally {
      active.current = false;
      setPending(false);
    }
    clear();
    done(result);
  }

  function submit(command: Command, revision: number | undefined, done: Completion) {
    if (active.current) return;
    const saved = retry.current;
    const sameCommand = saved && JSON.stringify(saved.command) === JSON.stringify(command);
    if (sameCommand) return run(saved, done);
    const request = attempt(command, revision);
    onNewAttempt?.(request.key);
    return run(request, done);
  }

  function confirm() {
    const current = confirmation.current;
    if (!current || !plan) return;
    const token = plan.confirmation_token;
    const saved = retry.current;
    const request =
      saved?.token === token ? saved : attempt(current.request.command, plan.revision, token);
    return run(request, current.done);
  }

  return {
    pending,
    error,
    plan,
    submit,
    confirm,
    clear,
    command: confirmation.current?.request.command,
  };
}

export type WriteFlow = ReturnType<typeof useWrite>;

const importErrors: Record<string, string> = {
  invalid_url: 'Укажите корректную ссылку на объявление',
  unsupported_source: 'Укажите ссылку на объявление Дрома',
  duplicate_listing: 'Этот автомобиль уже добавлен в сравнение',
  missing_price: 'Не удалось получить цену автомобиля из объявления',
  listing_unavailable: 'Не удалось получить данные объявления. Проверьте ссылку',
  source_forbidden: 'Импорт ограничен источником',
  edge_rate_limited: 'Слишком много запросов',
  source_invalid_response: 'Не удалось получить данные объявления. Проверьте ссылку',
  source_identity_mismatch: 'Не удалось получить данные объявления. Проверьте ссылку',
  source_rate_limited: 'Источник временно ограничил загрузку объявлений',
};
export function importError(error: ApiError) {
  if (error.code === 'replay_invalidated') return saveError(error);
  const contextual = ['unsupported_source', 'listing_unavailable', 'source_unavailable'];
  const message =
    error.details && contextual.includes(error.code)
      ? error.details.message
      : (importErrors[error.code] ?? 'Не удалось загрузить объявление. Попробуйте ещё раз');
  return error.retryAfter ? `${message}. Повторите через ${error.retryAfter} сек.` : message;
}

export function saveError(error: ApiError, deleting = false) {
  if (error.code === 'revision_conflict')
    return 'Данные изменились. Проверьте новые значения и повторите действие.';
  if (error.code === 'replay_invalidated')
    return 'Результат предыдущего запроса недоступен. Проверьте текущее состояние автомобиля перед новым действием.';
  if (error.code === 'operation_in_progress') return 'Запрос ещё выполняется. Повторите позже.';
  if (error.code === 'replay_expired') return 'Срок повтора истёк. Проверьте обновлённые данные.';
  if (error.code === 'amount_out_of_range') return 'Проверьте сумму. Превышен допустимый предел.';
  return deleting
    ? 'Не удалось удалить запись. Попробуйте ещё раз.'
    : 'Не удалось сохранить изменения. Попробуйте ещё раз.';
}
