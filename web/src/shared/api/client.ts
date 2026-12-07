import { z } from 'zod';

type ErrorKind = 'http' | 'network' | 'invalid_response';
type ApiPath = `/api/${string}`;
type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  signal?: AbortSignal;
  keepalive?: boolean;
  operation?: { key: string; revision?: number; token?: string };
};

const revision = z.int().positive();
const contractError = z.object({
  code: z.string(),
  message: z.string(),
  current_revision: revision.optional(),
  confirmation: z
    .object({
      revision,
      items: z.array(
        z.object({
          kind: z.string().min(1).max(64),
          key: z.string().min(1),
          title: z.string().min(1),
          amount: z.int().min(0).max(1e12).nullable(),
          included: z.boolean().nullable(),
        }),
      ),
      before_total: z
        .int()
        .min(1 - 1e12)
        .max(2e12),
      after_total: z
        .int()
        .min(1 - 1e12)
        .max(2e12)
        .nullable(),
      confirmation_token: z.string().min(1).max(2048),
      expires_at: z.iso.datetime(),
    })
    .optional(),
  field_errors: z.array(z.object({ field: z.string(), reason: z.string() })).optional(),
});

export type DisplayConfirmation = NonNullable<z.infer<typeof contractError>['confirmation']>;

export class ApiError extends Error {
  constructor(
    public readonly kind: ErrorKind,
    public readonly code: string,
    message: string,
    public readonly status?: number,
    cause?: unknown,
    public readonly details?: z.infer<typeof contractError>,
    public readonly retryAfter?: number,
  ) {
    super(message, { cause });
    this.name = 'ApiError';
  }
}

type ApiClientOptions = {
  baseUrl: string;
  getToken?: () => string | null;
  onUnauthorized?: () => void;
  platform?: 'web';
  onAnalyticsConfig?: (enabled: boolean) => void;
  fetcher?: typeof fetch;
};

export function apiUrl(baseUrl: string, path: string) {
  return baseUrl.replace(/\/+$/, '') + path;
}

export function createApiClient({
  baseUrl,
  getToken,
  onUnauthorized,
  platform,
  onAnalyticsConfig,
  fetcher = fetch,
}: ApiClientOptions) {
  async function request<Result>(
    path: ApiPath,
    { method = 'GET', body, signal, keepalive, operation }: RequestOptions = {},
  ): Promise<Result> {
    const headers = new Headers({ Accept: 'application/json' });
    if (platform) headers.set('X-Client-Platform', platform);
    const token = getToken?.();
    if (token) headers.set('Authorization', 'Bearer ' + token);
    if (body !== undefined) headers.set('Content-Type', 'application/json');
    if (operation) {
      headers.set('Idempotency-Key', operation.key);
      if (operation.revision !== undefined)
        headers.set('X-Car-Revision', String(operation.revision));
      if (operation.token) headers.set('X-Confirmation-Token', operation.token);
    }

    let response: Response;
    try {
      response = await fetcher(apiUrl(baseUrl, path), {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
        keepalive,
      });
    } catch (cause) {
      if (signal?.aborted) throw cause;
      throw new ApiError(
        'network',
        'network_error',
        'Не удалось связаться с сервером.',
        undefined,
        cause,
      );
    }

    if (path === '/api/cars' && response.ok) {
      onAnalyticsConfig?.(response.headers.get('X-Product-Analytics') === 'on');
    }
    if (path === '/api/analytics/events') {
      if (response.headers.get('X-Product-Analytics') === 'off' || response.status === 401)
        onAnalyticsConfig?.(false);
    } else if (response.status === 401 && token) {
      onUnauthorized?.();
    }
    if (response.status === 204) return undefined as Result;

    let payload: unknown;
    try {
      payload = await response.json();
    } catch (cause) {
      if (signal?.aborted) throw cause;
      if (response.ok) {
        throw new ApiError(
          'invalid_response',
          'invalid_json',
          'Сервер вернул некорректный ответ.',
          response.status,
          cause,
        );
      }
    }

    if (!response.ok) {
      const parsed = contractError.safeParse(payload);
      const data = parsed.data;
      const invalidConflict =
        (data?.code === 'confirmation_required' &&
          (!data.confirmation || response.status !== 409)) ||
        (data?.code === 'revision_conflict' && (!data.current_revision || response.status !== 409));
      const details = invalidConflict ? undefined : data;
      const retryHeader = response.headers.get('Retry-After') ?? '';
      const seconds = /^[1-9]\d*$/.test(retryHeader) ? Number(retryHeader) : undefined;
      throw new ApiError(
        'http',
        details?.code ?? 'http_' + response.status,
        details?.message ?? 'Сервер не смог выполнить запрос.',
        response.status,
        undefined,
        details,
        Number.isSafeInteger(seconds) ? seconds : undefined,
      );
    }

    return payload as Result;
  }

  return { request };
}
