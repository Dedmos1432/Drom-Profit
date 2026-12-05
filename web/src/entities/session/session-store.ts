import type { AppConfig } from '@/shared/config/env';

export const sessionDataKey = ['session-data'] as const;

export function sessionStorageKey({ mode, baseUrl, scenario }: AppConfig) {
  return [
    mode === 'mock' ? 'drom-profit.session.mock.2.0' : 'drom-profit.session.v1',
    mode,
    scenario,
    encodeURIComponent(baseUrl.replace(/\/+$/, '')),
  ].join('.');
}

export function createSessionStore(
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>,
  key: string,
  issue: () => Promise<string>,
  locks?: LockManager,
) {
  async function load() {
    const saved = storage.getItem(key);
    const token = saved || (await issue());
    if (!saved) storage.setItem(key, token);
    return { token };
  }

  async function loadExclusive() {
    return locks ? await locks.request(key, load) : await load();
  }

  let pending: ReturnType<typeof load> | undefined;
  return {
    load() {
      pending ??= loadExclusive().finally(() => {
        pending = undefined;
      });
      return pending;
    },
    clear() {
      storage.removeItem(key);
    },
  };
}
