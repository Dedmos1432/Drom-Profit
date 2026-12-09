import { offerAssessment } from '@/entities/comparison/economy';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import openapi from '../../../shared/openapi.yaml?raw';
import vectors from '../../../shared/proposals/negotiation-2.0.0/vectors.json';
import refinement from '../../../shared/fixtures/refinement-vectors.json';
import { inputs } from '@/entities/comparison/validation';
import { cleanDemoCar, demoCars } from './demo';
import overrideVectors from '../../../shared/fixtures/override-vectors.json';
import { createApiClient } from '@/shared/api/client';
import type { ApiError } from '@/shared/api/client';
import { attempt, send } from '@/entities/comparison/contract';
import type { Car, Command, Schema } from '@/entities/comparison/contract';
import { mergeCars } from '@/entities/comparison/useCars';
import { isField, overrideInput } from '@/entities/comparison/validation';
import { project } from './aggregate';
import { mvpHandlers } from './mvp-handlers';

const baseUrl = 'https://api.example.test';
const server = setupServer(
  ...mvpHandlers({ mode: 'mock', scenario: 'empty', baseUrl }, localStorage, undefined, 0),
);
const demo = (id: number) => `https://auto.drom.ru/demo/${id}.html`;
const importCommand = (url: string): Command => ({
  route: '/api/cars/import',
  method: 'post',
  body: { url },
});

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => localStorage.clear());
afterAll(() => server.close());

async function session() {
  const anonymous = createApiClient({ baseUrl });
  const { token } = await anonymous.request<Schema['Session']>('/api/session', { method: 'POST' });
  return createApiClient({ baseUrl, getToken: () => token });
}

describe('MSW OpenAPI 3.0', () => {
  it.each(overrideVectors)('validates the shared override case $case', (vector) => {
    if (!isField(vector.field)) throw new Error(vector.field);
    const body =
      vector.case === 'future_year'
        ? { ...vector.body, value: new Date().getUTCFullYear() + 1 }
        : vector.body;
    const result = overrideInput(vector.field).safeParse(body);
    expect(result.success).toBe(vector.accepted);
    if (result.success && 'expected_comment' in vector) {
      expect(result.data.comment).toBe(vector.expected_comment);
    }
  });

  it('imports a partial snapshot, replays a lost response and rejects the same listing under a variant URL', async () => {
    const api = await session();
    const request = attempt(importCommand(demo(990000003)));
    const car = (await send(api, request))!;
    expect(car).toMatchObject({
      revision: 1,
      has_user_records: false,
      accident_status: 'unchecked',
      effective_characteristics: { owner_count: null, sunroof: null },
    });
    expect(car.body_parts).toHaveLength(13);
    expect(await send(api, request)).toEqual(car);
    await expect(
      send(api, attempt(importCommand('https://auto.drom.ru/demo/990000003.html?o=1#data'))),
    ).rejects.toMatchObject({ code: 'duplicate_listing' });
    await expect(
      send(api, attempt(importCommand('https://auto.drom.ru/demo/0990000003.html'))),
    ).rejects.toMatchObject({ status: 400, code: 'invalid_url' });
    await expect(
      send(api, { ...request, command: importCommand(demo(990000001)) }),
    ).rejects.toMatchObject({ code: 'idempotency_conflict' });
    await expect(send(api, attempt(importCommand(demo(990000901))))).rejects.toMatchObject({
      status: 422,
      code: 'missing_price',
    });
    await expect(send(api, attempt(importCommand(demo(990000902))))).rejects.toMatchObject({
      status: 429,
      code: 'source_rate_limited',
      retryAfter: 12,
    });
    expect(await api.request<Car[]>('/api/cars')).toEqual([car]);
    const other = await session();
    expect(await other.request<Car[]>('/api/cars')).toEqual([]);
    await expect(other.request(`/api/cars/${car.id}`)).rejects.toMatchObject({ status: 404 });
  });

  it('matches Demo source errors and resolves historical aliases to the same snapshot', async () => {
    const api = await session();
    const imported = await send(api, attempt(importCommand(demo(101))));
    expect(imported?.listing).toMatchObject({
      listing_id: '990000001',
      image_url: 'https://assets.example.test/demo/vehicles/camry-xv50-silver.jpg',
    });
    await expect(send(api, attempt(importCommand(demo(990000001))))).rejects.toMatchObject({
      status: 409, code: 'duplicate_listing',
    });
    for (const url of [demo(999), 'https://auto.drom.ru/example/hybrid/990100001.html']) {
      const expected = url === demo(999) ? [404, 'listing_unavailable'] : [400, 'unsupported_source'];
      await expect(send(api, attempt(importCommand(url)))).rejects.toMatchObject({
        status: expected[0], code: expected[1],
      });
    }
  });

  it('exposes every OpenAPI operation and checks authentication or command headers', async () => {
    const { token } = await createApiClient({ baseUrl }).request<Schema['Session']>('/api/session', { method: 'POST' });
    const api = createApiClient({ baseUrl, getToken: () => token });
    const car = (await send(api, attempt(importCommand(demo(990000001)))))!;
    const item = '00000000-0000-4000-8000-000000000001';
    const params: Record<string, string> = { car_id: car.id, item_id: item, part_id: 'hood', field: 'mileage_km' };
    let path = '';
    let count = 0;
    for (const line of openapi.split(/\r?\n/)) {
      const match = /^ {2}(\/api\/[^:]+):$/.exec(line);
      if (match) path = match[1]!;
      if (line === 'components:') break;
      const verb = /^ {4}(get|post|put|delete):$/.exec(line)?.[1]?.toUpperCase();
      if (!verb) continue;
      const address = path.replace(/\{([^}]+)\}/g, (_, key: string) => params[key]!);
      const response = await fetch(baseUrl + address, {
        method: verb,
        headers: {
          Authorization: 'Bearer ' + token,
          'Idempotency-Key': crypto.randomUUID(),
          'X-Car-Revision': '0',
          'Content-Type': 'application/json',
        },
        body: verb === 'POST' || verb === 'PUT' ? '{}' : undefined,
      });
      const expected = path === '/api/session' ? 201 : verb === 'GET' ? 200 : 422;
      expect(response.status, verb + ' ' + path).toBe(expected);
      expect(response.headers.get('Cache-Control')).toBe('no-store');
      count++;
    }
    expect(count).toBe(36);
  });

  it('keeps expense identity, inclusion and explicit zero through edits and confirms a single destructive change', async () => {
    const api = await session();
    const imported = (await send(api, attempt(importCommand(demo(990000001)))))!;
    const params = { car_id: imported.id };
    let car = imported;
    async function apply(command: Command) {
      car = (await send(api, attempt(command, car.revision)))!;
    }

    await apply({
      route: '/api/cars/{car_id}/defects',
      method: 'post',
      params,
      body: { title: 'Синтетический недостаток', severity: 'minor' },
    });
    const [defect] = car.defects;
    const [expense] = car.expenses;
    expect(car.technical_status).toBe('found');
    expect(car.economy.unpriced_expense_count).toBe(1);
    await apply({
      route: '/api/cars/{car_id}/expenses/{item_id}/amount',
      method: 'put',
      params: { ...params, item_id: expense!.id },
      body: { amount: 0 },
    });
    expect(car.economy.unpriced_expense_count).toBe(0);
    await apply({
      route: '/api/cars/{car_id}/expenses/{item_id}/inclusion',
      method: 'put',
      params: { ...params, item_id: expense!.id },
      body: { included: false },
    });
    await apply({
      route: '/api/cars/{car_id}/defects/{item_id}',
      method: 'put',
      params: { ...params, item_id: defect!.id },
      body: { title: 'Уточнённый недостаток', severity: 'critical' },
    });
    expect(car.expenses).toMatchObject([
      { id: expense!.id, amount: 0, included: false, title: 'Уточнённый недостаток' },
    ]);

    const command: Command = {
      route: '/api/cars/{car_id}/technical-status',
      method: 'put',
      params,
      body: { status: 'clear' },
    };
    const first = attempt(command, car.revision);
    const error = (await send(api, first).catch((e: unknown) => e)) as ApiError;
    const plan = error.details?.confirmation;
    expect(error.code).toBe('confirmation_required');
    expect(plan?.items).toMatchObject([
      { kind: 'expense', key: expense!.id, amount: 0, included: false },
      { kind: 'inspection', key: 'defects' },
      { kind: 'defect', key: car.defects[0]!.id },
    ]);
    await expect(send(api, { ...first, token: plan!.confirmation_token })).rejects.toMatchObject({
      code: 'confirmation_required',
    });
    expect(plan?.after_total).toBe(plan?.before_total);
    const confirmed = attempt(command, car.revision, plan!.confirmation_token);
    expect(confirmed.key).not.toBe(first.key);
    const saved = (await send(api, confirmed))!;
    expect(saved).toMatchObject({
      technical_status: 'clear',
      defects: [],
      expenses: [],
      benefits: [{ source_key: 'technical_clear', amount: null }],
    });
    expect(await send(api, confirmed)).toEqual(saved);
    await expect(send(api, attempt(command, car.revision))).rejects.toMatchObject({
      code: 'revision_conflict',
      details: { current_revision: saved.revision },
    });
  });

  it('uses the same aggregate for overrides, checks, report, notes and money', async () => {
    const api = await session();
    let car = (await send(api, attempt(importCommand(demo(990000001)))))!;
    const params = { car_id: car.id };
    async function apply(command: Command) {
      car = (await send(api, attempt(command, car.revision)))!;
    }

    await apply({
      route: '/api/cars/{car_id}/overrides/{field}',
      method: 'put',
      params: { ...params, field: 'sunroof' },
      body: { value: 'yes' },
    });
    expect(car).toMatchObject({
      listing: { characteristics: { sunroof: null } },
      effective_characteristics: { sunroof: 'yes' },
    });
    expect(car.benefits[0]).toMatchObject({ source_key: 'sunroof', amount: null });
    await apply({
      route: '/api/cars/{car_id}/overrides/{field}',
      method: 'delete',
      params: { ...params, field: 'sunroof' },
    });
    expect(car.benefits).toEqual([]);
    await apply({
      route: '/api/cars/{car_id}/legal',
      method: 'put',
      params,
      body: { status: 'found', categories: ['pledge', 'registration_restrictions', 'arrest'] },
    });
    expect(car.legal.categories).toEqual(['registration_restrictions', 'pledge', 'arrest']);
    await apply({
      route: '/api/cars/{car_id}/usage',
      method: 'put',
      params,
      body: { status: 'clear', categories: [] },
    });
    expect(car.benefits.some((item) => item.source_key === 'usage_clear')).toBe(true);
    await apply({
      route: '/api/cars/{car_id}/accidents',
      method: 'post',
      params,
      body: { date_or_period: null, description: 'Синтетический пример', severity: 'unknown' },
    });
    expect(car.accident_status).toBe('found');
    await apply({
      route: '/api/cars/{car_id}/accidents/{item_id}',
      method: 'delete',
      params: { ...params, item_id: car.accidents[0]!.id },
    });
    expect(car.accident_status).toBe('unchecked');
    await apply({
      route: '/api/cars/{car_id}/body/{part_id}',
      method: 'put',
      params: { ...params, part_id: 'hood' },
      body: {
        status: 'painted',
        repair_required: true,
        paint_thickness_um: 0,
        comment: 'Синтетический замер',
      },
    });
    expect(car.body_summary).toMatchObject({
      painted_count: 1,
      repair_count: 1,
      checked_count: 1,
      all_clear: false,
    });
    expect(car.expenses).toMatchObject([
      { origin: 'body_repair', amount: null, body_part_id: 'hood' },
    ]);
    await apply({
      route: '/api/cars/{car_id}/notes',
      method: 'post',
      params,
      body: { title: null, text: 'Один абзац.\n\nЕщё абзац.' },
    });
    const note = car.notes[0]!;
    await apply({
      route: '/api/cars/{car_id}/notes/{item_id}',
      method: 'put',
      params: { ...params, item_id: note.id },
      body: { title: 'Проверка', text: note.text },
    });
    await apply({
      route: '/api/cars/{car_id}/report',
      method: 'put',
      params,
      body: { url: 'https://reports.example.test/car' },
    });
    await apply({ route: '/api/cars/{car_id}/report', method: 'delete', params });
    expect(car).toMatchObject({
      report_url: null,
      notes: [{ title: 'Проверка', text: note.text }],
      legal: { status: 'found' },
    });
    await apply({
      route: '/api/cars/{car_id}/expenses',
      method: 'post',
      params,
      body: { title: 'Осмотр', amount: 7000 },
    });
    await apply({
      route: '/api/cars/{car_id}/benefits',
      method: 'post',
      params,
      body: { title: 'Зимняя резина', amount: 10000 },
    });
    await apply({
      route: '/api/cars/{car_id}/negotiation',
      method: 'put',
      params,
      body: { negotiated_price: 2285000 },
    });
    expect(car.economy).toMatchObject({
      comparison_total: 2282000,
      red_tag_amount: 7000,
      green_tag_amount: 10000,
    });
  });

  it('tombstones previous responses, retains deletion replay and rejects stale list entries', async () => {
    const api = await session();
    const importRequest = attempt(importCommand(demo(990000003)));
    const car = (await send(api, importRequest))!;
    const command: Command = {
      route: '/api/cars/{car_id}',
      method: 'delete',
      params: { car_id: car.id },
    };
    const plan = (await send(api, attempt(command, 1)).catch(
      (error: ApiError) => error.details?.confirmation,
    )) as Schema['Confirmation'];
    expect(plan.after_total).toBeNull();
    const request = attempt(command, 1, plan.confirmation_token);
    expect(await send(api, request)).toBeUndefined();
    expect(await send(api, request)).toBeUndefined();
    await expect(send(api, importRequest)).rejects.toMatchObject({ code: 'replay_invalidated' });
    expect(await api.request('/api/cars')).toEqual([]);
    const newer = { ...car, revision: 2 };
    expect(mergeCars([car], [newer], new Set())).toEqual([newer]);
    expect(mergeCars([car], [], new Set([car.id]))).toEqual([]);
  });

  it('matches every shared economic example and leaves the market valuation out', () => {
    for (const original of [...demoCars('showcase'), ...demoCars('negative')]) {
      const updated = structuredClone(original);
      updated.listing.market_valuation = 1;
      expect(project(updated)).toBe(true);
      expect(updated.economy).toEqual(original.economy);
    }
  });
  it.each(vectors.economy)('matches the 2.0 mock calculation for $name', ({ input, expected }) => {
    const car = structuredClone(cleanDemoCar);
    car.listing.price = input.listing_price;
    car.listing.market_valuation = input.market_valuation;
    car.negotiation.negotiated_price = input.negotiated_price;
    car.expenses = input.expenses.map((item) => ({
      ...item,
      id: crypto.randomUUID(),
      title: 'Расход',
      origin: 'manual',
      body_part_id: null,
      technical_defect_id: null,
      source_comment: null,
    }));
    car.benefits = input.benefits.map((item) => ({
      ...item,
      id: crypto.randomUUID(),
      title: 'Преимущество',
      origin: 'manual',
      source_key: null,
    }));
    const { seller_discount, assessment, assessment_basis, ...amounts } = expected;
    expect(project(car)).toBe(true);
    expect(car.economy).toMatchObject(amounts);
    expect(car.negotiation.seller_discount).toBe(seller_discount);
    expect(offerAssessment(car).gap).toBe(
      assessment === 'unavailable' ? null : amounts.target_price_gap,
    );
    if (assessment !== 'unavailable')
      expect(offerAssessment(car).direction.startsWith('Цена объявления')).toBe(
        assessment_basis === 'listing',
      );
  });
});


it.each(refinement.wire)('validates refinement wire $schema / $body', ({ schema, body, valid }) => {
  expect((schema === 'BodyPartInput' ? inputs.body : inputs.defects).safeParse(body).success).toBe(valid);
});

it.each(refinement.body.filter(({ id }) => /^body\.(unchecked|original|painted|replaced)\./.test(id)))(
  'projects the agreed body state $id', async ({ input, expected }) => {
    const api = await session();
    const car = (await send(api, attempt(importCommand(demo(990000001)))))!;
    const after = await api.request<Car>(`/api/cars/${car.id}/body/hood`, {
      method: 'PUT', body: input, operation: { revision: car.revision, key: crypto.randomUUID() },
    });
    expect(after.body_parts.find(({ part_id }) => part_id === 'hood')).toMatchObject({
      status: expected.status, work_kind: expected.work_kind,
    });
    expect(after.body_summary).toMatchObject({
      checked_count: expected.checked_count, normal_count: expected.normal_count,
      repair_count: expected.repair_count, replacement_required_count: expected.replacement_required_count,
      painted_count: expected.painted_count, replaced_count: expected.replaced_count,
    });
    expect(after.expenses).toHaveLength(expected.linkedExpenseCount!);
  },
);

it('updates the same linked expense from either form and confirms loss of an excluded zero', async () => {
  const api = await session();
  let car = (await send(api, attempt(importCommand(demo(990000001)))))!;
  const write = (method: 'POST' | 'PUT', path: string, body: unknown, token?: string) =>
    api.request<Car>(`/api/cars/${car.id}${path}`, { method, body,
      operation: { key: crypto.randomUUID(), revision: car.revision, token } });
  const create = { title: 'Тестовый недостаток', severity: 'minor', requires_remediation: false };
  car = await write('POST', '/defects', create);
  expect(car.expenses).toHaveLength(0);
  const target = '/defects/' + car.defects[0]!.id;
  car = await write('PUT', target, { ...create, requires_remediation: true });
  const expense = car.expenses[0]!;
  expect(expense.amount).toBeNull();
  car = await write('PUT', '/expenses/' + expense.id + '/amount', { amount: 1500 });
  car = await write('PUT', target, { title: 'После уточнения', severity: 'minor' });
  expect(car.expenses[0]).toMatchObject({ id: expense.id, amount: 1500, title: 'После уточнения' });
  car = await write('PUT', target, { ...create, requires_remediation: true, estimated_work_amount: 0 });
  car = await write('PUT', '/expenses/' + expense.id + '/inclusion', { included: false });
  const request = await write('PUT', target, create).catch((error: ApiError) => error);
  if (!('details' in request)) throw new Error('Expected confirmation');
  expect(request.details?.confirmation?.items).toEqual([
    expect.objectContaining({ kind: 'expense', key: expense.id, amount: 0, included: false }),
  ]);
  expect((await api.request<Car>(`/api/cars/${car.id}`)).expenses).toHaveLength(1);
  car = await write('PUT', target, create, request.details?.confirmation?.confirmation_token);
  expect(car.expenses).toHaveLength(0);
  expect(car.defects[0]?.requires_remediation).toBe(false);
});
