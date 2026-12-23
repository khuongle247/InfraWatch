import { describe, expect, it } from 'vitest';
import { createApiClient } from './apiClient.js';

describe('API client', () => {
  it('joins the configured API base URL to a caller-provided path', async () => {
    let requestedUrl;
    const client = createApiClient({
      baseUrl: 'https://api.example.test/api/v1/',
      fetchImpl: async (url) => {
        requestedUrl = url;
        return new Response('{"data":"ok"}', { status: 200 });
      },
    });

    const result = await client.request('/resource?limit=5');

    expect(requestedUrl).toBe('https://api.example.test/api/v1/resource?limit=5');
    expect(result).toEqual({ data: 'ok' });
  });

  it('normalizes backend HTTP error envelopes without assuming a success shape', async () => {
    const client = createApiClient({
      fetchImpl: async () => new Response(JSON.stringify({
        detail: {
          code: 'NOT_FOUND',
          message: 'Environment was not found.',
          details: [{ field: 'id' }],
        },
      }), {
        status: 404,
        headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'request-123' },
      }),
    });

    await expect(client.request('/resource/unknown')).rejects.toMatchObject({
      status: 404,
      code: 'NOT_FOUND',
      message: 'Environment was not found.',
      details: [{ field: 'id' }],
      requestId: 'request-123',
    });
  });

  it('preserves the documented API error envelope and request identifier', async () => {
    const client = createApiClient({
      fetchImpl: async () => new Response(JSON.stringify({
        error: {
          code: 'UPSTREAM_TIMEOUT',
          message: 'The monitoring source timed out.',
          details: [{ source: 'monitoring' }],
          request_id: 'request-456',
        },
      }), { status: 504, headers: { 'Content-Type': 'application/json' } }),
    });

    await expect(client.request('/resource')).rejects.toMatchObject({
      status: 504,
      code: 'UPSTREAM_TIMEOUT',
      message: 'The monitoring source timed out.',
      details: [{ source: 'monitoring' }],
      requestId: 'request-456',
    });
  });

  it('normalizes network failures and preserves their cause', async () => {
    const networkFailure = new TypeError('connection refused');
    const client = createApiClient({
      fetchImpl: async () => { throw networkFailure; },
    });

    await expect(client.request('/resource')).rejects.toMatchObject({
      code: 'NETWORK_ERROR',
      status: null,
      cause: networkFailure,
    });
  });

  it('aborts requests that exceed the configured timeout', async () => {
    const client = createApiClient({
      timeoutMs: 5,
      fetchImpl: async (_url, { signal }) => new Promise((_resolve, reject) => {
        signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), {
          once: true,
        });
      }),
    });

    await expect(client.request('/slow-resource')).rejects.toMatchObject({
      code: 'TIMEOUT_ERROR',
      status: null,
    });
  });

  it('preserves caller cancellation instead of reporting it as a timeout or network error', async () => {
    const controller = new AbortController();
    const client = createApiClient({
      timeoutMs: 1000,
      fetchImpl: async (_url, { signal }) => new Promise((_resolve, reject) => {
        signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), {
          once: true,
        });
      }),
    });
    const request = client.request('/cancelled-resource', { signal: controller.signal });
    controller.abort();

    await expect(request).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('returns null for an empty successful response', async () => {
    const client = createApiClient({
      fetchImpl: async () => new Response(null, { status: 204 }),
    });

    await expect(client.request('/resource')).resolves.toBeNull();
  });
});
