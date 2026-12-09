import { afterAll, afterEach, beforeAll, expect, it } from 'vitest';
import { setupServer } from 'msw/node';
import vectors from '../../../shared/fixtures/confirmation-plan-vectors.json';
import { confirmationOverrides } from '../../../shared/fixtures/refinement-vectors.json';
import type { Car, Schema } from '@/entities/comparison/contract';
import { ApiError, createApiClient } from '@/shared/api/client';
import { mvpHandlers } from './mvp-handlers';

const baseUrl = 'https://api.example.test';
const server = setupServer(
  ...mvpHandlers({ mode: 'mock', scenario: 'empty', baseUrl }, localStorage, undefined, 0),
);
beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
afterEach(() => localStorage.clear());
afterAll(() => server.close());

type Step = { method: string; path: string; body?: unknown; capture?: Record<string, string> };
const groups = ['accidents', 'defects', 'expenses', 'benefits', 'notes'] as const;

const confirmationVectors = vectors.map((vector) => ({
  ...vector,
  ...confirmationOverrides.find(({ id }) => id === vector.id),
}));
it.each(confirmationVectors)('matches Backend confirmation vector: $id', async (vector) => {
  const anonymous = createApiClient({ baseUrl });
  const { token } = await anonymous.request<Schema['Session']>('/api/session', { method: 'POST' });
  const api = createApiClient({ baseUrl, getToken: () => token });
  let car = await api.request<Car>('/api/cars/import', {
    method: 'POST',
    body: { url: 'https://auto.drom.ru/demo/990000001.html' },
    operation: { key: crypto.randomUUID() },
  });
  const ids = new Map<string, string>();
  const resolve = (value: string) => value.replace(/\{([^}]+)\}/g, (_, key) => {
    const id = ids.get(key);
    if (!id) throw new Error('Missing fixture capture: ' + key);
    return id;
  });
  const get = () => api.request<Car>(`/api/cars/${car.id}`);
  const execute = (step: Step, planToken?: string) =>
    api.request<Car>(`/api/cars/${car.id}${resolve(step.path)}`, {
      method: step.method as 'POST' | 'PUT',
      body: step.body,
      operation: { key: crypto.randomUUID(), revision: car.revision, token: planToken },
    });

  for (const step of vector.setup as Step[]) {
    car = await execute(step);
    for (const [alias, pointer] of Object.entries(step.capture ?? {})) {
      const [group, index] = pointer.split('/');
      const item = car[group as (typeof groups)[number]][Number(index)];
      if (!item) throw new Error('Missing fixture pointer: ' + pointer);
      ids.set(alias, item.id);
    }
  }

  const before = car;
  const items = vector.losses.map((item) => ({ ...item, key: resolve(item.key) }));
  if (items.length) {
    const result = await execute(vector.command).catch((error: unknown) => error);
    expect(result).toBeInstanceOf(ApiError);
    const error = result as ApiError;
    expect(error).toMatchObject({ status: 409, code: 'confirmation_required' });
    const plan = error.details!.confirmation!;
    expect(plan.revision).toBe(before.revision);
    expect(plan.items).toEqual(items);
    expect(plan.before_total).toBe(before.economy.comparison_total);
    expect(await get()).toEqual(before);
    car = await execute(vector.command, plan.confirmation_token);
    expect(plan.after_total).toBe(car.economy.comparison_total);
  } else {
    car = await execute(vector.command);
  }

  expect(car).toMatchObject(vector.final);
  expect(await get()).toEqual(car);
  const removed = new Set([
    ...(vector.plainRemovals ?? []).map(resolve),
    ...items.map(({ key }) => key),
  ]);
  for (const group of groups) {
    for (const prior of before[group]) {
      const actual = car[group].find((item) => item.id === prior.id);
      expect(actual).toEqual(removed.has(prior.id) ? undefined : prior);
    }
  }
  expect(car.economy.comparison_total - before.economy.comparison_total).toBe(vector.totalDelta ?? 0);
});
