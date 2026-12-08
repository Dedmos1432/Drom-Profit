// Copy to src/r3-witnesses.test.ts in the isolated Web checkout and run explicitly.
import { afterAll, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import { attempt, send, type Schema } from '@/entities/comparison/contract';
import { offerAssessment } from '@/entities/comparison/economy';
import { importError } from '@/entities/comparison/useWrite';
import { demoCars } from '@/mocks/demo';
import { mvpHandlers } from '@/mocks/mvp-handlers';
import { ApiError, createApiClient } from '@/shared/api/client';
import { statusLabels } from '@/widgets/car-records/forms';

it('distinguishes an unchecked accident history from an explicitly clear check', () => {
  expect(statusLabels.accidents.unchecked).toBe('Не проверено');
  expect(statusLabels.accidents.clear).toBe('Не обнаружены');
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

const baseUrl = 'https://api.example.test';
const server = setupServer(...mvpHandlers({ mode: 'mock', scenario: 'empty', baseUrl }, localStorage, undefined, 0));
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterAll(() => {
  server.close();
  localStorage.clear();
});

it('records that MSW replaces a clear check with a new category and drops its comment immediately', async () => {
  const anonymous = createApiClient({ baseUrl });
  const { token } = await anonymous.request<Schema['Session']>('/api/session', { method: 'POST' });
  const api = createApiClient({ baseUrl, getToken: () => token });
  const imported = (await send(api, attempt({
    route: '/api/cars/import',
    method: 'post',
    body: { url: 'https://auto.drom.ru/demo/990000001.html' },
  })))!;
  const legal = (body: Schema['LegalCheckInput'], revision: number) => send(api, attempt({
    route: '/api/cars/{car_id}/legal',
    method: 'put',
    params: { car_id: imported.id },
    body,
  }, revision));
  const cleared = (await legal({ status: 'clear', categories: [], comment: 'Синтетический комментарий' }, imported.revision))!;
  const updated = await legal({ status: 'found', categories: ['pledge'], comment: null }, cleared.revision);
  expect(updated?.legal).toEqual({ status: 'found', categories: ['pledge'], comment: null });
});
