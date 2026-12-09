import { delay, http, HttpResponse } from 'msw';
import type { ZodType } from 'zod';
import demoAliases from '../../../shared/fixtures/demo-aliases.json';
import { apiUrl } from '@/shared/api/client';
import { MONEY_INPUT_FIELDS, parseMoneyJson } from '@/shared/api/money';
import type { AppConfig } from '@/shared/config/env';
import type { Car, Command, Confirmation, Schema } from '@/entities/comparison/contract';
import { inputs, isField, overrideInput } from '@/entities/comparison/validation';
import { losses, partNames, project } from './aggregate';
import { change } from './commands';
import { cleanDemoCar, demoCars, demoSnapshots, upgradeDemoRecords } from './demo';

const aliases: Record<string, string> = demoAliases;
const replayMs = 24 * 60 * 60 * 1000;
const confirmationMs = 5 * 60 * 1000;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
type Replay = {
  fingerprint: string;
  expires: number;
  carId: string;
  status: number;
  result?: Car;
  invalidated?: boolean;
};
type Store = {
  cars: Car[];
  replay: Record<string, Replay>;
  plans: Record<string, { command: string; expires: number; initialKey: string }>;
};

const response = <T extends Parameters<typeof HttpResponse.json>[0]>(
  body: T,
  status = 200,
  headers?: HeadersInit,
) => {
  const responseHeaders = new Headers(headers);
  responseHeaders.set('Cache-Control', 'no-store');
  return HttpResponse.json(body, { status, headers: responseHeaders });
};

const errors = {
  invalid_url: [400, 'Укажите корректную ссылку на объявление.'],
  unsupported_source: [400, 'Можно добавить только объявление Дрома.'],
  invalid_request: [400, 'Некорректный запрос.'],
  unauthorized: [401, 'Требуется токен сессии.'],
  source_forbidden: [403, 'Источник отказал в доступе.'],
  not_found: [404, 'Запись не найдена.'],
  listing_unavailable: [404, 'Объявление недоступно или снято с продажи.'],
  method_not_allowed: [405, 'Метод не поддерживается.'],
  duplicate_listing: [409, 'Этот автомобиль уже добавлен.'],
  revision_conflict: [409, 'Данные автомобиля изменились.'],
  confirmation_required: [409, 'Нужно подтвердить изменение.'],
  idempotency_conflict: [409, 'Ключ уже использован для другого запроса.'],
  operation_in_progress: [409, 'Операция ещё выполняется.'],
  replay_invalidated: [409, 'Ранее сохранённый результат запроса недоступен.'],
  validation_error: [422, 'Исправьте данные.'],
  amount_out_of_range: [422, 'Недопустимая сумма.'],
  missing_price: [422, 'В объявлении нет цены.'],
  source_rate_limited: [429, 'Источник временно ограничил запросы.'],
  internal_error: [500, 'Сервер не смог выполнить запрос.'],
  source_identity_mismatch: [502, 'Источник вернул другое объявление.'],
  source_invalid_response: [502, 'Не удалось прочитать данные объявления.'],
  source_unavailable: [503, 'Источник временно недоступен.'],
} as const;
type ErrorCode = keyof typeof errors;

function failure(
  code: ErrorCode,
  details?: {
    field_errors?: Schema['FieldError'][];
    confirmation?: Confirmation;
    current_revision?: number;
  },
  override?: string,
) {
  const [status, message] = errors[code];
  const headers: HeadersInit | undefined =
    code === 'unauthorized'
      ? { 'WWW-Authenticate': 'Bearer' }
      : code === 'source_rate_limited'
        ? { 'Retry-After': '12' }
        : undefined;
  return response({ code, message: override ?? message, ...details }, status, headers);
}

function invalid(
  field: string,
  reason: Schema['FieldError']['reason'] = 'invalid_value',
  code: 'validation_error' | 'amount_out_of_range' = 'validation_error',
) {
  return failure(code, { field_errors: [{ field, reason, message: errors[code][1] }] });
}

const errorListings: Record<string, ErrorCode> = {
  '990000901': 'missing_price',
  '990000902': 'source_rate_limited',
  '990000903': 'source_forbidden',
  '990000904': 'source_unavailable',
  '990000905': 'source_invalid_response',
  '990000906': 'source_identity_mismatch',
};

function normalizeListing(value: string) {
  if (!/^https:\/\//i.test(value) || /[^\x21-\x7e]/.test(value) || value.includes('\\')) return 'invalid_url';
  const url = URL.parse(value);
  const authority = /^https:\/\/([^/?#]+)/i.exec(value)?.[1];
  if (!url || !authority || authority.toLowerCase() !== url.hostname) return 'invalid_url';
  const demo = /^\/demo\/([1-9][0-9]{0,11})\.html(?=[?#]|$)/.exec(value.slice(8 + authority.length));
  if (demo) return url.hostname === 'auto.drom.ru' ? (aliases[demo[1]!] ?? demo[1]!) : 'unsupported_source';
  const livePath = /^(?:\/[A-Za-z0-9_-]+){2,3}\/[1-9][0-9]{3,11}\.html$/;
  if (!/^[a-z0-9-]+\.drom\.ru$/.test(url.hostname)) return 'unsupported_source';
  if (!url.pathname.toLowerCase().startsWith('/demo/') && livePath.test(url.pathname))
    return 'demo_only';
  return 'invalid_url';
}

function canonical(value: unknown): string {
  return JSON.stringify(value, (_, entry: unknown) =>
    entry && typeof entry === 'object' && !Array.isArray(entry)
      ? Object.fromEntries(Object.entries(entry).sort(([a], [b]) => a.localeCompare(b)))
      : entry,
  );
}

const forms: Record<string, ZodType> = {
  import: inputs.import,
  report: inputs.report,
  negotiation: inputs.negotiation,
  legal: inputs.legal,
  usage: inputs.usage,
  'accident-status': inputs.status,
  'technical-status': inputs.status,
  accidents: inputs.accidents,
  defects: inputs.defects,
  notes: inputs.notes,
  body: inputs.body,
  expenses: inputs.position,
  benefits: inputs.position,
};
const collections = ['accidents', 'defects', 'notes', 'expenses', 'benefits'];
function routeSpec(section: string, item?: string, action?: string) {
  if (
    (action && !['expenses', 'benefits'].includes(section)) ||
    (action && action !== 'amount' && action !== 'inclusion')
  )
    return;
  if (!section) return { methods: ['GET', 'DELETE'] };
  if (section === 'overrides' && item && !action) return { methods: ['PUT', 'DELETE'] };
  if (section === 'body' && item && !action) return { methods: ['PUT'] };
  if (collections.includes(section))
    return { methods: action ? ['PUT'] : item ? ['PUT', 'DELETE'] : ['POST'] };
  if (Object.hasOwn(forms, section) && section !== 'import' && !item)
    return { methods: ['report', 'negotiation'].includes(section) ? ['PUT', 'DELETE'] : ['PUT'] };
}

function replayResponse(entry: Replay) {
  if (entry.invalidated) return failure('replay_invalidated');
  return entry.status === 204
    ? new HttpResponse(null, { status: 204, headers: { 'Cache-Control': 'no-store' } })
    : response(entry.result, entry.status);
}

export function mvpHandlers(
  config: AppConfig,
  storage: Pick<Storage, 'getItem' | 'setItem'>,
  locks?: LockManager,
  importDelay = 350,
) {
  const prefix = 'drom-profit.mock.2.0.' + config.scenario + '.';
  const pending = new Map<string, string>();
  const retriedLists = new Set<string>();
  const load = (token: string): Store | null => {
    const data = JSON.parse(storage.getItem(prefix + token) ?? 'null') as Store | null;
    if (!data) return null;
    data.cars = data.cars.map((car) => ({ ...car, ...upgradeDemoRecords(car) }));
    for (const replay of Object.values(data.replay)) {
      if (replay.result) replay.result = { ...replay.result, ...upgradeDemoRecords(replay.result) };
    }
    return data;
  };
  const save = (token: string, data: Store) =>
    storage.setItem(prefix + token, JSON.stringify(data));
  return [
    http.post(apiUrl(config.baseUrl, '/api/session'), () => {
      const token = 'mock-' + crypto.randomUUID();
      const cars = demoCars(config.scenario);
      save(token, { cars, replay: {}, plans: {} });
      return response({ token, token_type: 'bearer' }, 201);
    }),
    http.post(apiUrl(config.baseUrl, '/api/analytics/events'), async ({ request }) => {
      const token = request.headers.get('Authorization')?.match(/^Bearer (mock-[a-f\d-]+)$/)?.[1];
      if (!token || !load(token)) return failure('unauthorized');
      const body: unknown = await request.json().catch(() => undefined);
      if (!body || typeof body !== 'object' || !('version' in body) || body.version !== 1 ||
          !('platform' in body) || !['web', 'android'].includes(String(body.platform)) ||
          !('events' in body) || !Array.isArray(body.events) || !body.events.length || body.events.length > 20)
        return invalid('body');
      return new HttpResponse(null, { status: 204, headers: { 'Cache-Control': 'no-store', 'X-Product-Analytics': 'off' } });
    }),
    http.all(apiUrl(config.baseUrl, '/api/cars/*'), handle),
    http.all(apiUrl(config.baseUrl, '/api/cars'), handle),
  ];

  async function handle({ request }: { request: Request }) {
    const token =
      request.headers.get('Authorization')?.match(/^Bearer (mock-[a-f\d-]+)$/)?.[1] ?? '';
    if (!token || !load(token)) return failure('unauthorized');
    const basePath = new URL(apiUrl(config.baseUrl, '/api/cars')).pathname;
    const path = new URL(request.url).pathname;
    const [carId, section = '', item, action, trailing] = path
      .slice(basePath.length + 1)
      .split('/');
    const importing = carId === 'import' && !section;
    const spec = importing
      ? { methods: ['POST'] }
      : carId
        ? routeSpec(section, item, action)
        : { methods: ['GET'] };
    if (!spec || trailing) return failure('not_found');
    if (!spec.methods.includes(request.method)) {
      return response({ code: 'method_not_allowed', message: errors.method_not_allowed[1] }, 405, {
        Allow: spec.methods.join(', '),
      });
    }
    if (!importing && carId && !uuid.test(carId)) return invalid('car_id', 'invalid_format');
    if (item && collections.includes(section) && !uuid.test(item))
      return invalid('item_id', 'invalid_format');
    if (request.method === 'GET') {
      const cars = load(token)!.cars;
      if (!carId) {
        if (config.scenario === 'list-error' && !retriedLists.has(token)) {
          retriedLists.add(token);
          return failure('internal_error');
        }
        return response(cars);
      }
      const car = cars.find((value) => value.id === carId);
      return car ? response(car) : failure('not_found');
    }

    const key = request.headers.get('Idempotency-Key') ?? '';
    const rawRevision = request.headers.get('X-Car-Revision') ?? '';
    const revision = /^[1-9]\d*$/.test(rawRevision) ? Number(rawRevision) : NaN;
    const confirmation = request.headers.get('X-Confirmation-Token') ?? '';
    if (!uuid.test(key)) return invalid('Idempotency-Key', 'invalid_format');
    if (!importing && !Number.isSafeInteger(revision))
      return invalid('X-Car-Revision', 'invalid_integer');
    if (confirmation.length > 2048) return invalid('X-Confirmation-Token', 'out_of_range');

    const field = section === 'overrides' && item && isField(item) ? item : undefined;
    if (section === 'overrides' && !field) return invalid('field');
    if (section === 'body' && (!item || !Object.hasOwn(partNames, item))) return invalid('part_id');
    let body: unknown;
    if (section === 'negotiation' && request.method === 'DELETE' && (await request.text()))
      return invalid('body');
    if (request.method !== 'DELETE') {
      try {
        const strictInts =
          field && ['year', 'mileage_km', 'power_hp', 'owner_count'].includes(field)
            ? new Set([...MONEY_INPUT_FIELDS, 'value'])
            : MONEY_INPUT_FIELDS;
        body = await parseMoneyJson(await request.text(), strictInts);
      } catch {
        return failure('invalid_request');
      }
      const schema = field
        ? overrideInput(field)
        : action === 'amount'
          ? inputs.amount
          : action === 'inclusion'
            ? inputs.inclusion
            : forms[importing ? 'import' : section];
      if (!schema) return failure('not_found');
      const input = schema.safeParse(body);
      if (!input.success) {
        if (
          typeof body === 'object' &&
          body &&
          'amount' in body &&
          typeof body.amount === 'number' &&
          body.amount > 1e12
        ) {
          return invalid('amount', 'out_of_range', 'amount_out_of_range');
        }
        const issue = input.error.issues[0];
        if (section === 'negotiation') {
          if (!body || typeof body !== 'object' || Array.isArray(body))
            return invalid('body', 'invalid_type');
          if (issue?.code === 'unrecognized_keys') return invalid(issue.keys[0] ?? 'body');
          const price = (body as { negotiated_price?: unknown }).negotiated_price;
          if (price === undefined) return invalid('negotiated_price', 'required');
          if (typeof price !== 'number') return invalid('negotiated_price', 'invalid_integer');
          if (price > 1e12)
            return invalid('negotiated_price', 'out_of_range', 'amount_out_of_range');
          return invalid('negotiated_price', price < 0 ? 'invalid_negative' : 'out_of_range');
        }
        return invalid(String(issue?.path[0] ?? 'body'));
      }
      body = input.data;
    }
    const importedId = importing
      ? normalizeListing((body as Schema['ImportRequest']).url)
      : undefined;
    if (importedId === 'invalid_url' || importedId === 'unsupported_source')
      return failure(importedId);
    if (importedId === 'demo_only')
      return failure('unsupported_source', undefined, 'Импорт реальных объявлений недоступен в демонстрационном режиме');
    const digest = canonical([request.method, path, body, revision]);
    const fingerprint = canonical([digest, confirmation]);
    const pendingKey = token + '/' + key;
    const running = pending.get(pendingKey);
    if (running)
      return failure(running === fingerprint ? 'operation_in_progress' : 'idempotency_conflict');
    if (importing) pending.set(pendingKey, fingerprint);

    try {
      if (importing && importDelay) await delay(importDelay);
      return locks ? await locks.request(prefix + token, transact) : transact();
    } finally {
      if (importing) pending.delete(pendingKey);
    }

    function transact() {
      const data = load(token);
      if (!data) return failure('unauthorized');
      const now = Date.now();
      data.replay = Object.fromEntries(
        Object.entries(data.replay).filter(([, entry]) => entry.expires > now),
      );
      data.plans = Object.fromEntries(
        Object.entries(data.plans).filter(([, plan]) => plan.expires > now),
      );
      const saved = data.replay[key];
      if (saved)
        return saved.fingerprint === fingerprint
          ? replayResponse(saved)
          : failure('idempotency_conflict');

      const record = (id: string, status: number, result?: Car) => {
        const entry = { fingerprint, expires: now + replayMs, status, result, carId: id };
        data.replay[key] = entry;
        save(token, data);
        return replayResponse(entry);
      };

      if (importedId) {
        if (data.cars.some((value) => value.listing.listing_id === importedId))
          return failure('duplicate_listing');
        const code = errorListings[importedId];
        if (code) return failure(code);
        const snapshot = demoSnapshots.find((value) => value.listing_id === importedId);
        if (!snapshot) return failure('listing_unavailable', undefined, 'Демонстрационное объявление не найдено');
        const car = {
          ...structuredClone(cleanDemoCar),
          listing: snapshot,
          id: crypto.randomUUID(),
          created_at: new Date().toISOString(),
        };
        project(car);
        data.cars.push(car);
        return record(car.id, 201, car);
      }

      const index = data.cars.findIndex((car) => car.id === carId);
      if (index < 0) return failure('not_found');
      const current = data.cars[index]!;
      if (revision !== current.revision)
        return failure('revision_conflict', { current_revision: current.revision });
      let next: Car | undefined;
      if (section) {
        next = structuredClone(current);
        const target =
          '/api/cars/{car_id}/' +
          section +
          (item
            ? section === 'overrides'
              ? '/{field}'
              : section === 'body'
                ? '/{part_id}'
                : '/{item_id}'
            : '') +
          (action ? '/' + action : '');
        const cmd = {
          route: target,
          method: request.method.toLowerCase(),
          body,
          params: { car_id: carId, item_id: item, field, part_id: item },
        } as Command;
        const code = change(next, cmd);
        if (code === 'not_found') return failure(code);
        if (code && section === 'negotiation') return invalid('negotiated_price');
        if (code) return invalid(code === 'validation_error' ? 'status' : code, 'incompatible_state');
        if (!project(next, cmd)) return invalid('amount', 'out_of_range', 'amount_out_of_range');
      }

      const items = losses(current, next, section);
      const plan = data.plans[confirmation];
      if (items.length && (!plan?.initialKey || plan.command !== digest || plan.initialKey === key)) {
        const confirmation_token = crypto.randomUUID();
        const expires = now + confirmationMs;
        data.plans[confirmation_token] = { command: digest, expires, initialKey: key };
        save(token, data);
        return failure('confirmation_required', {
          confirmation: {
            revision,
            items,
            confirmation_token,
            expires_at: new Date(expires).toISOString(),
            before_total: current.economy.comparison_total,
            after_total: next?.economy.comparison_total ?? null,
          },
        });
      }
      if (!next) {
        data.cars.splice(index, 1);
        for (const replay of Object.values(data.replay)) {
          if (replay.carId === current.id) {
            delete replay.result;
            replay.invalidated = true;
          }
        }
        return record(current.id, 204);
      }
      if (canonical(next) !== canonical(current)) next.revision++;
      data.cars[index] = next;
      return record(current.id, request.method === 'POST' ? 201 : 200, next);
    }
  }
}
