import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from './api/client';
import type { components } from './api/schema';
import { createAnalytics, studyFromUrl } from './analytics';

type Batch = components['schemas']['AnalyticsBatch'];
afterEach(() => vi.useRealTimers());

it('waits for opt-in config, deduplicates config updates and flushes once on pagehide', async () => {
  vi.useFakeTimers();
  const send = vi.fn<(batch: Batch, keepalive: boolean) => Promise<void>>().mockResolvedValue(undefined);
  const telemetry = createAnalytics(send, () => ({ study: 'pilot01', participant: 'R01' }));
  telemetry.open('legal');
  await vi.advanceTimersByTimeAsync(30_000);
  expect(send).not.toHaveBeenCalled();
  telemetry.configure(true);
  telemetry.configure(true);
  telemetry.open('description');
  await telemetry.flush(true);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send.mock.calls[0]?.[1]).toBe(true);
  expect(send.mock.calls[0]?.[0].events).toMatchObject([
    { event: 'app_opened', study: 'pilot01', participant: 'R01' },
    { event: 'feature_opened', feature: 'description' },
  ]);
  await telemetry.flush();
  expect(send).toHaveBeenCalledTimes(1);
});

it('bounds the queue and batches, preserves stable IDs on the only retry', async () => {
  vi.useFakeTimers();
  const send = vi.fn<(batch: Batch, keepalive: boolean) => Promise<void>>()
    .mockRejectedValueOnce(new ApiError('http', 'internal_error', 'Synthetic', 500))
    .mockResolvedValue(undefined);
  const telemetry = createAnalytics(send, () => ({}));
  telemetry.configure(true);
  for (let index = 0; index < 70; index++) telemetry.open('technical');
  await vi.advanceTimersByTimeAsync(90_000);
  const batches = send.mock.calls.map(([batch]) => batch.events);
  expect(batches.map((events) => events.length)).toEqual([20, 20, 20, 10]);
  expect(batches[0]).toEqual(batches[1]);
  expect(new Set(batches.slice(1).flat().map(({ id }) => id)).size).toBe(50);
});

it('stops after the second failure and clears pending events on disable', async () => {
  vi.useFakeTimers();
  const send = vi.fn().mockRejectedValue(new Error('Synthetic'));
  const telemetry = createAnalytics(send, () => ({}));
  telemetry.configure(true);
  await vi.advanceTimersByTimeAsync(90_000);
  expect(send).toHaveBeenCalledTimes(2);
  telemetry.open('notes');
  telemetry.configure(false);
  await vi.advanceTimersByTimeAsync(90_000);
  expect(send).toHaveBeenCalledTimes(2);
});

it('keeps only opaque study codes and participant codes', () => {
  expect(studyFromUrl(new URL('https://example.test/?study=pilot01&participant=R01'))).toEqual({ study: 'pilot01', participant: 'R01' });
  expect(studyFromUrl(new URL('https://example.test/?study=personal-name&participant=R01'))).toEqual({});
  expect(studyFromUrl(new URL('https://example.test/?study=study12&participant=personal-name'))).toEqual({ study: 'study12' });
});
