import assert from 'node:assert/strict';
import test from 'node:test';
import { ApiError, createApiClient } from './apiClient.js';

test('joins the configured API base URL to a caller-provided path', async () => {
  let requestedUrl;
  const client = createApiClient({
    baseUrl: 'https://api.example.test/api/v1/',
    fetchImpl: async (url) => {
      requestedUrl = url;
      return new Response('{"data":"ok"}', { status: 200 });
    },
  });

  const result = await client.request('/resource?limit=5');

  assert.equal(requestedUrl, 'https://api.example.test/api/v1/resource?limit=5');
  assert.deepEqual(result, { data: 'ok' });
});

test('normalizes backend HTTP error envelopes without assuming a success shape', async () => {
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

  await assert.rejects(client.request('/resource/unknown'), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 404);
    assert.equal(error.code, 'NOT_FOUND');
    assert.equal(error.message, 'Environment was not found.');
    assert.deepEqual(error.details, [{ field: 'id' }]);
    assert.equal(error.requestId, 'request-123');
    return true;
  });
});

test('preserves the documented API error envelope and request identifier', async () => {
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

  await assert.rejects(client.request('/resource'), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 504);
    assert.equal(error.code, 'UPSTREAM_TIMEOUT');
    assert.equal(error.message, 'The monitoring source timed out.');
    assert.deepEqual(error.details, [{ source: 'monitoring' }]);
    assert.equal(error.requestId, 'request-456');
    return true;
  });
});

test('normalizes network failures and preserves their cause', async () => {
  const networkFailure = new TypeError('connection refused');
  const client = createApiClient({
    fetchImpl: async () => { throw networkFailure; },
  });

  await assert.rejects(client.request('/resource'), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.code, 'NETWORK_ERROR');
    assert.equal(error.status, null);
    assert.equal(error.cause, networkFailure);
    return true;
  });
});

test('returns null for an empty successful response', async () => {
  const client = createApiClient({
    fetchImpl: async () => new Response(null, { status: 204 }),
  });

  assert.equal(await client.request('/resource'), null);
});
