import type { components, paths } from '@/shared/api/schema';
import type { z } from 'zod';
import type { inputs } from './validation';
import type { createApiClient } from '@/shared/api/client';

export type Schema = components['schemas'];
export type Car = Schema['CarDetail'];
export type Confirmation = Schema['Confirmation'];
export type Part = Schema['BodyPart'];
export type Field = Schema['Override']['field'];
export type Status = Schema['StatusInput']['status'];

type Method = 'post' | 'put' | 'delete';
type CarPath = Exclude<keyof paths, '/api/session'>;
type PathParameters<Path extends string> = Path extends `${string}{${infer Param}}${infer Rest}`
  ? Param | PathParameters<Rest>
  : never;

type CommandFor<Path extends CarPath, Verb extends Method> = undefined extends paths[Path][Verb]
  ? never
  : { route: Path; method: Verb } & ([PathParameters<Path>] extends [never]
      ? { params?: never }
      : { params: Record<PathParameters<Path>, string> }) &
      (paths[Path][Verb] extends {
        requestBody: { content: { 'application/json': infer Body } };
      }
        ? { body: Path extends '/api/cars/{car_id}/body/{part_id}' ? z.output<typeof inputs.body> : Body }
        : { body?: never });

export type Command = {
  [Path in CarPath]: { [Verb in Method]: CommandFor<Path, Verb> }[Method];
}[CarPath];

export type Attempt = {
  command: Command;
  key: string;
  revision?: number;
  token?: string;
  startedAt: number;
};

export function attempt(command: Command, revision?: number, token?: string): Attempt {
  return { command, revision, token, key: crypto.randomUUID(), startedAt: Date.now() };
}

export function targetId(command: Command) {
  return command.params && 'car_id' in command.params ? command.params.car_id : undefined;
}

export function send(api: ReturnType<typeof createApiClient>, request: Attempt) {
  const { command, key, revision, token } = request;
  const path = command.route.replace(/\{([^}]+)\}/g, (_, param: string) => {
    const params: Record<string, string> | undefined = command.params;
    return encodeURIComponent(params?.[param] ?? '');
  }) as `/api/${string}`;

  return api.request<Car | undefined>(path, {
    method: command.method === 'post' ? 'POST' : command.method === 'put' ? 'PUT' : 'DELETE',
    body: command.body,
    operation: { key, revision, token },
    signal: AbortSignal.timeout(35_000),
  });
}

export const comparisonKey = ['session-data', 'comparison', '3.0.0'] as const;
