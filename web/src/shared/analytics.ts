import type { components } from './api/schema';
import { ApiError } from './api/client';

type Event = components['schemas']['ClientAnalyticsEvent'];
type Batch = components['schemas']['AnalyticsBatch'];
export type AnalyticsFeature = NonNullable<Event['feature']>;
type Send = (batch: Batch, keepalive: boolean) => Promise<void>;
type Entry = { event: Event; attempts: number };

const MAX_QUEUE = 50;
const BATCH_SIZE = 20;
const WAIT = 15_000;

export function studyFromUrl(url: URL): Pick<Event, 'study' | 'participant'> {
  const study = url.searchParams.get('study');
  const participant = url.searchParams.get('participant');
  return study && /^(pilot|study)[0-9]{2,6}$/.test(study)
    ? { study, ...(participant && /^R[0-9]{2,6}$/.test(participant) ? { participant } : {}) }
    : {};
}

export function createAnalytics(send: Send, label: () => Pick<Event, 'study' | 'participant'>) {
  let queue: Entry[] = [];
  let enabled = false;
  let sending = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let study: ReturnType<typeof label> | undefined;

  function schedule(delay = WAIT) {
    if (enabled && queue.length && timer === undefined && !sending)
      timer = setTimeout(() => void flush(), delay);
  }

  function add(event: Event['event'], id: string = crypto.randomUUID(), fields: Partial<Event> = {}) {
    if (!enabled || queue.length >= MAX_QUEUE) return;
    queue.push({ event: { ...fields, event, id, occurred_at: new Date().toISOString() }, attempts: 0 });
    schedule();
  }

  function configure(active: boolean) {
    study ??= label();
    if (active === enabled) return;
    enabled = active;
    if (enabled) add('app_opened', undefined, study);
    else {
      clearTimeout(timer);
      timer = undefined;
      queue = [];
    }
  }

  async function flush(keepalive = false) {
    clearTimeout(timer);
    timer = undefined;
    if (!enabled || !queue.length || sending) return;
    sending = true;
    const batch = queue.slice(0, BATCH_SIZE);
    let delay = WAIT;
    let retry = false;
    try {
      batch.forEach((entry) => entry.attempts++);
      await send({ version: 1, platform: 'web', events: batch.map(({ event }) => event) }, keepalive);
    } catch (error) {
      retry = !(error instanceof ApiError) || error.kind === 'network' ||
        error.status === 429 || (error.status ?? 0) >= 500;
      if (error instanceof ApiError && error.retryAfter) {
        delay = Math.max(WAIT, error.retryAfter * 1_000);
        if (delay > 120_000) retry = false;
      }
    } finally {
      queue = queue.filter((entry) => !batch.includes(entry) || (retry && entry.attempts < 2));
      sending = false;
      schedule(delay);
    }
  }

  return {
    configure,
    flush,
    open: (feature: AnalyticsFeature) => add('feature_opened', undefined, { feature }),
    submitted: (id: string) => add('import_submitted', id),
  };
}
