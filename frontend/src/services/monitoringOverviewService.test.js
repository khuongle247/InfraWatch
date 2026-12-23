import { describe, expect, it } from 'vitest';
import { ApiError } from './apiClient.js';
import {
  loadMonitoringOverview,
  normalizeMonitoringOverview,
} from './monitoringOverviewService.js';

const overviewResponse = {
  data: {
    nodes: { total: 24, up: 22, down: 1, unknown: 1 },
    containers: { total: 86, running: 82, exited: 3, unknown: 1 },
    services: { total: 12, up: 11, down: 1, degraded: 0, unknown: 0 },
    alerts: { firing: 3, critical: 1, warning: 2, info: 0, inhibited: 1 },
    incidents: { open: 2, detected: 1, acknowledged: 1, investigating: 0 },
    avg_resource_usage: {
      cpu_usage_percent: 41.8,
      memory_usage_percent: 64.2,
      disk_usage_percent: 53,
    },
    data_sources: {
      postgresql: { status: 'UP', latency_ms: 4, error: null },
      prometheus: { status: 'UP', latency_ms: 18, error: null },
      alertmanager: { status: 'DOWN', latency_ms: 5002, error: 'Alertmanager unavailable.' },
    },
  },
  meta: {
    warnings: [{ code: 'ALERTMANAGER_UNAVAILABLE', message: 'Alerts are unavailable.' }],
  },
};

function createClient(responses) {
  const requests = [];
  return {
    requests,
    client: {
      async request(path, options) {
        requests.push({ path, options });
        if (!(path in responses)) throw new Error(`Unexpected request: ${path}`);
        const response = responses[path];
        if (response instanceof Error) throw response;
        return response;
      },
    },
  };
}

describe('monitoring overview adapter', () => {
  it('normalizes API-017 summary fields and preserves partial-source warnings', () => {
    expect(normalizeMonitoringOverview(overviewResponse)).toEqual({
      overview: overviewResponse.data,
      warnings: overviewResponse.meta.warnings,
    });
  });

  it('preserves null sections from the documented partial overview response', () => {
    const response = {
      data: {
        ...overviewResponse.data,
        nodes: null,
        containers: null,
        services: null,
        alerts: null,
        incidents: null,
        avg_resource_usage: null,
      },
      meta: { warnings: [] },
    };

    expect(normalizeMonitoringOverview(response)).toEqual({
      overview: response.data,
      warnings: [],
    });
  });

  it('requests the unscoped Backend overview when all environments are selected', async () => {
    const { client, requests } = createClient({
      '/monitoring/overview': overviewResponse,
    });

    await expect(loadMonitoringOverview({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
    })).resolves.toEqual({
      overview: overviewResponse.data,
      warnings: overviewResponse.meta.warnings,
    });

    expect(requests.map(({ path }) => path)).toEqual(['/monitoring/overview']);
  });

  it('resolves a Data Center from Backend metadata and sends its ID to API-017', async () => {
    const { client, requests } = createClient({
      '/environments?sort=name&page=1&page_size=100': {
        data: [{ id: 'dc-id', name: 'Operations', type: 'ON_PREM' }],
        meta: { pagination: { total_pages: 1 } },
      },
      '/environments/dc-id': {
        data: {
          id: 'dc-id',
          name: 'Operations',
          type: 'ON_PREM',
          metadata: { dc: 'lab-dc' },
        },
      },
      '/monitoring/overview?environment_id=dc-id': overviewResponse,
    });

    await loadMonitoringOverview({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
      environment: 'dc',
    });

    expect(requests.map(({ path }) => path)).toEqual([
      '/environments?sort=name&page=1&page_size=100',
      '/environments/dc-id',
      '/monitoring/overview?environment_id=dc-id',
    ]);
  });

  it('classifies a Data Center using node metadata when environment metadata is absent', async () => {
    const { client, requests } = createClient({
      '/environments?sort=name&page=1&page_size=100': {
        data: [{ id: 'dc-id', name: 'Operations', type: 'ON_PREM' }],
        meta: { pagination: { total_pages: 1 } },
      },
      '/environments/dc-id': {
        data: { id: 'dc-id', name: 'Operations', type: 'ON_PREM', metadata: {} },
      },
      '/nodes?environment_id=dc-id&sort=node_id&page=1&page_size=100': {
        data: [{ id: 'node-id', dc: 'lab-dc', rack: 'rack-01' }],
        meta: { pagination: { total_pages: 1 } },
      },
      '/monitoring/overview?environment_id=dc-id': overviewResponse,
    });

    await loadMonitoringOverview({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
      environment: 'dc',
    });

    expect(requests.map(({ path }) => path)).toContain(
      '/nodes?environment_id=dc-id&sort=node_id&page=1&page_size=100',
    );
    expect(requests.at(-1).path).toBe('/monitoring/overview?environment_id=dc-id');
  });

  it('rejects malformed or partial count shapes instead of presenting them as valid overview data', () => {
    expect(() => normalizeMonitoringOverview({
      ...overviewResponse,
      data: { ...overviewResponse.data, nodes: { total: 1, up: -1, down: 0, unknown: 0 } },
    })).toThrowError(expect.objectContaining({ code: 'INVALID_API_RESPONSE' }));
  });

  it('does not silently switch to demo data when API configuration or requests fail', async () => {
    await expect(loadMonitoringOverview({ baseUrl: '' })).rejects.toMatchObject({
      code: 'API_NOT_CONFIGURED',
    });

    const failure = new ApiError('Backend is unavailable.', { code: 'NETWORK_ERROR' });
    const { client } = createClient({ '/monitoring/overview': failure });
    await expect(loadMonitoringOverview({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
    })).rejects.toBe(failure);
  });
});
