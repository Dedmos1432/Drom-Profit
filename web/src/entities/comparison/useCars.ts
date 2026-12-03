import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRef } from 'react';
import { useSession } from '@/entities/session/SessionBoundary';
import { comparisonKey, send, targetId } from './contract';
import type { Attempt, Car } from './contract';

export function mergeCars(incoming: Car[], current: Car[], deleted: ReadonlySet<string>) {
  const byId = new Map(current.map((car) => [car.id, car]));
  return incoming
    .filter((car) => !deleted.has(car.id))
    .map((car) => {
      const known = byId.get(car.id);
      return known && known.revision >= car.revision ? known : car;
    });
}

export function useCars() {
  const { api } = useSession();
  const client = useQueryClient();
  const deleted = useRef(new Set<string>());
  const query = useQuery({
    queryKey: comparisonKey,
    queryFn: async ({ signal }) => {
      const observed = client.getQueryData<Car[]>(comparisonKey) ?? [];
      const incoming = await api.request<Car[]>('/api/cars', { signal });
      if (!signal.aborted) {
        const present = new Set(incoming.map((car) => car.id));
        for (const car of observed) {
          if (!present.has(car.id)) deleted.current.add(car.id);
        }
      }
      return mergeCars(incoming, client.getQueryData<Car[]>(comparisonKey) ?? [], deleted.current);
    },
  });

  async function write(request: Attempt) {
    const result = await send(api, request);
    const id = targetId(request.command);
    if (!result && id && request.command.route === '/api/cars/{car_id}') {
      deleted.current.add(id);
    }
    await client.cancelQueries({ queryKey: comparisonKey });
    client.setQueryData<Car[]>(comparisonKey, (previous = []) => {
      if (!result) return previous.filter((car) => !deleted.current.has(car.id));
      if (deleted.current.has(result.id)) return previous;
      const updated = previous.some((car) => car.id === result.id)
        ? previous.map((car) =>
            car.id === result.id && car.revision < result.revision ? result : car,
          )
        : request.command.route === '/api/cars/import'
          ? [...previous, result]
          : previous;
      return updated.filter((car) => !deleted.current.has(car.id));
    });
    return result;
  }

  return { ...query, write, refresh: () => query.refetch({ throwOnError: true }) };
}
