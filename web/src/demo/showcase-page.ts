import snapshots from '../../../shared/fixtures/import-snapshots.json';
import { createSessionStore, sessionStorageKey } from '@/entities/session/session-store';
import { ApiError, createApiClient } from '@/shared/api/client';
import { readConfig } from '@/shared/config/env';
import type { Car, Schema } from '@/entities/comparison/contract';
import { importError } from '@/entities/comparison/useWrite';

const config = readConfig();
const button = document.querySelector<HTMLButtonElement>('#prepare')!;
const status = document.querySelector<HTMLParagraphElement>('#status')!;
const links = document.querySelector<HTMLUListElement>('#listings')!;
for (const snapshot of snapshots) {
  const item = document.createElement('li');
  item.id = snapshot.listing_id;
  item.textContent = snapshot.brand + ' ' + snapshot.model + ' · ' + snapshot.listing_url;
  links.append(item);
}

if (config.mode === 'real') {
  let token: string | null = null;
  const api = createApiClient({ baseUrl: config.baseUrl, getToken: () => token });
  const session = createSessionStore(
    localStorage,
    sessionStorageKey(config),
    async () => (await api.request<Schema['Session']>('/api/session', { method: 'POST' })).token,
    navigator.locks,
  );
  button.disabled = false;
  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      status.textContent = 'Подготавливаем демонстрационные автомобили…';
      token = (await session.load()).token;
      const cars = await api.request<Car[]>('/api/cars');
      const saved = new Set(cars.map((car) => car.listing.listing_url));
      for (const { listing_url: url } of snapshots) {
        if (saved.has(url)) continue;
        await api.request<Car>('/api/cars/import', {
          method: 'POST',
          body: { url },
          operation: { key: crypto.randomUUID() },
        });
      }
      status.textContent = 'Шесть демонстрационных автомобилей готовы. Откройте сравнение в этом профиле.';
    } catch (error) {
      status.textContent = error instanceof ApiError
        ? importError(error)
        : 'Не удалось подготовить витрину. Проверьте запуск Backend.';
    } finally {
      button.disabled = false;
    }
  });
} else {
  status.textContent = 'Откройте страницу в Showcase или Demo с настоящим Backend.';
}
