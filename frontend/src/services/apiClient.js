const configuredBaseUrl = import.meta.env?.VITE_API_BASE_URL ?? '';

export const API_BASE_URL = configuredBaseUrl.trim();

export class ApiError extends Error {
  constructor(message, { status = null, code = 'API_ERROR', details = null, requestId = null, cause = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
    if (cause) this.cause = cause;
  }
}

function joinBaseAndPath(baseUrl, path) {
  const base = String(baseUrl ?? '').replace(/\/+$/, '');
  const endpoint = String(path).replace(/^\/+/, '');
  return base ? `${base}/${endpoint}` : `/${endpoint}`;
}

async function readResponseBody(response) {
  const text = await response.text();
  if (!text) return null;

  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function normalizeHttpError(response, body) {
  const nestedError = body && typeof body === 'object' ? body.error : null;
  const detail = body && typeof body === 'object' ? body.detail : null;
  const payload = nestedError && typeof nestedError === 'object'
    ? nestedError
    : detail && typeof detail === 'object'
      ? detail
      : body && typeof body === 'object'
        ? body
        : {};
  const message = typeof nestedError === 'string'
    ? nestedError
    : typeof detail === 'string'
      ? detail
      : payload.message ?? response.statusText ?? `Request failed with status ${response.status}`;

  return new ApiError(message, {
    status: response.status,
    code: payload.code ?? 'HTTP_ERROR',
    details: payload.details ?? null,
    requestId: payload.request_id ?? payload.requestId ?? response.headers.get('X-Request-ID'),
  });
}

export function createApiClient({
  baseUrl = API_BASE_URL,
  timeoutMs = 10000,
  fetchImpl = (...args) => globalThis.fetch(...args),
} = {}) {
  return {
    async request(path, options = {}) {
      if (typeof path !== 'string' || path.length === 0) {
        throw new TypeError('An API path is required.');
      }

      const headers = new Headers(options.headers);
      if (!headers.has('Accept')) headers.set('Accept', 'application/json');

      const { timeoutMs: requestTimeoutMs = timeoutMs, signal, ...requestOptions } = options;
      const controller = new AbortController();
      let timedOut = false;
      let timeout;
      const abortFromCaller = () => controller.abort(signal.reason);
      if (signal?.aborted) {
        controller.abort(signal.reason);
      } else {
        signal?.addEventListener('abort', abortFromCaller, { once: true });
      }
      if (Number.isFinite(requestTimeoutMs) && requestTimeoutMs > 0) {
        timeout = setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, requestTimeoutMs);
      }

      let response;
      let body;
      try {
        response = await fetchImpl(joinBaseAndPath(baseUrl, path), {
          ...requestOptions,
          headers,
          signal: controller.signal,
        });
        body = await readResponseBody(response);
      } catch (cause) {
        if (timedOut) {
          throw new ApiError('The API request timed out. Try again.', {
            code: 'TIMEOUT_ERROR',
            cause,
          });
        }
        if (signal?.aborted || cause?.name === 'AbortError') throw cause;
        throw new ApiError('Unable to reach the API. Check the network connection and try again.', {
          code: 'NETWORK_ERROR',
          cause,
        });
      } finally {
        clearTimeout(timeout);
        signal?.removeEventListener('abort', abortFromCaller);
      }

      if (!response.ok) throw normalizeHttpError(response, body);
      return body;
    },
  };
}

export const apiClient = createApiClient();
