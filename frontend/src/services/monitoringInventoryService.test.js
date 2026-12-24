import { describe, expect, it, vi } from 'vitest';
import {
  loadMonitoringInventory,
  loadMonitoringResourceDetail,
} from './monitoringInventoryService.js';

function paginated(data, overrides = {}) {
  return {
    data,
    meta: {
      pagination: {
        page: 1,
        page_size: 20,
        total_items: data.length,
        total_pages: data.length ? 1 : 0,
      },
      warnings: [],
      ...overrides,
    },
  };
}

function clientWith(response) {
  return {
    request: vi.fn().mockResolvedValue(response),
  };
}

describe('monitoring inventory API service', () => {
  it('requests node inventory without optional slow metrics and keeps documented filters', async () => {
    const client = clientWith(paginated([{ id: 'node-uuid', node_id: 'node-01' }]));

    const result = await loadMonitoringInventory({
      resource: 'nodes',
      client,
      baseUrl: '/api/v1',
      query: 'web',
      status: 'UP',
      page: 2,
      pageSize: 10,
    });

    const [endpoint, options] = client.request.mock.calls[0];
    const query = new URLSearchParams(endpoint.split('?')[1]);
    expect(endpoint).toMatch(/^\/nodes\?/);
    expect(query.has('include')).toBe(false);
    expect(query.get('q')).toBe('web');
    expect(query.get('status')).toBe('UP');
    expect(query.get('page')).toBe('2');
    expect(query.get('page_size')).toBe('10');
    expect(options.signal).toBeUndefined();
    expect(result.records[0]).toMatchObject({
      id: 'node-uuid',
      nodeId: 'node-01',
      status: 'UNKNOWN',
      latestMetrics: null,
    });
  });

  it('does not request optional latest metrics for container inventory', async () => {
    const client = clientWith(paginated([{ id: 'container-uuid', name: 'api' }]));

    await loadMonitoringInventory({
      resource: 'containers',
      client,
      baseUrl: '/api/v1',
    });

    const endpoint = client.request.mock.calls[0][0];
    expect(new URLSearchParams(endpoint.split('?')[1]).has('include')).toBe(false);
  });

  it('requests active alerts with environment, state, severity and inhibited-state filters', async () => {
    const client = clientWith(paginated([]));

    await loadMonitoringInventory({
      resource: 'alerts',
      client,
      baseUrl: '/api/v1',
      environment: 'all',
      query: 'memory',
      status: 'FIRING',
      severity: 'WARNING',
    });

    const query = new URLSearchParams(client.request.mock.calls[0][0].split('?')[1]);
    expect(query.get('state')).toBe('FIRING');
    expect(query.get('severity')).toBe('WARNING');
    expect(query.get('include_inhibited')).toBe('true');
    expect(query.get('q')).toBe('memory');
  });

  it('uses the service API sort and protocol filters without changing the environment scope', async () => {
    const client = clientWith(paginated([]));

    await loadMonitoringInventory({
      resource: 'services',
      client,
      baseUrl: '/api/v1',
      query: 'billing',
      status: 'UNKNOWN',
      protocol: 'HTTPS',
      sort: 'created_at',
      page: 2,
      pageSize: 10,
    });

    const query = new URLSearchParams(client.request.mock.calls[0][0].split('?')[1]);
    expect(query.get('q')).toBe('billing');
    expect(query.get('status')).toBe('UNKNOWN');
    expect(query.get('protocol')).toBe('HTTPS');
    expect(query.get('sort')).toBe('created_at');
    expect(query.get('page')).toBe('2');
    expect(query.get('page_size')).toBe('10');
  });

  it('rejects unsupported service protocol and sort values before making a request', async () => {
    const client = clientWith(paginated([]));
    const options = { resource: 'services', client, baseUrl: '/api/v1' };

    await expect(loadMonitoringInventory({ ...options, protocol: 'FTP' }))
      .rejects.toThrow('Unsupported services protocol "FTP".');
    await expect(loadMonitoringInventory({ ...options, sort: '-created_at' }))
      .rejects.toThrow('Unsupported services sort "-created_at".');
    expect(client.request).not.toHaveBeenCalled();
  });

  it('resolves a UI environment category to the matching Backend environment UUID', async () => {
    const client = {
      request: vi.fn(async (endpoint) => {
        if (endpoint.startsWith('/environments?')) {
          return paginated([{
            id: 'cloud-environment-uuid',
            name: 'Cloud Simulation',
            type: 'CLOUD',
          }]);
        }
        return paginated([{ id: 'node-uuid', node_id: 'cloud-node-01' }]);
      }),
    };

    await loadMonitoringInventory({
      resource: 'nodes',
      client,
      baseUrl: '/api/v1',
      environment: 'cloud',
    });

    const nodeRequest = client.request.mock.calls
      .map(([endpoint]) => endpoint)
      .find((endpoint) => endpoint.startsWith('/nodes?'));
    expect(new URLSearchParams(nodeRequest.split('?')[1]).get('environment_id'))
      .toBe('cloud-environment-uuid');
  });

  it('preserves Backend partial-data warnings and rejects malformed pagination', async () => {
    const client = clientWith(paginated([], {
      warnings: [{ code: 'PROMETHEUS_UNAVAILABLE', message: 'Metrics are unavailable.' }],
    }));
    const result = await loadMonitoringInventory({
      resource: 'services',
      client,
      baseUrl: '/api/v1',
    });
    expect(result.warnings[0].code).toBe('PROMETHEUS_UNAVAILABLE');

    const invalidClient = clientWith({ data: [], meta: {} });
    await expect(loadMonitoringInventory({
      resource: 'services',
      client: invalidClient,
      baseUrl: '/api/v1',
    })).rejects.toMatchObject({ code: 'INVALID_API_RESPONSE' });
  });

  it('loads resource details using the Backend detail route', async () => {
    const detail = { id: 'service-uuid', name: 'Prometheus' };
    const client = clientWith({ data: detail, meta: { warnings: [] } });

    await expect(loadMonitoringResourceDetail({
      resource: 'services',
      id: detail.id,
      client,
    })).resolves.toMatchObject({
      record: {
        id: detail.id,
        name: detail.name,
        status: 'UNKNOWN',
        endpointUrl: null,
      },
      warnings: [],
    });
    expect(client.request).toHaveBeenCalledWith('/services/service-uuid', { signal: undefined });
  });

  it('normalizes each supported resource before returning it to dashboard consumers', async () => {
    const client = clientWith(paginated([
      { id: 'container-uuid', name: 'worker', status: 'running', node_id: 'node-uuid' },
    ]));

    const result = await loadMonitoringInventory({
      resource: 'containers',
      client,
      baseUrl: '/api/v1',
    });

    expect(result.records).toMatchObject([{
      id: 'container-uuid',
      name: 'worker',
      nodeId: 'node-uuid',
      status: 'RUNNING',
    }]);
  });

  it('keeps an empty API data array empty instead of substituting fixtures', async () => {
    const client = clientWith(paginated([]));

    const result = await loadMonitoringInventory({
      resource: 'alerts',
      client,
      baseUrl: '/api/v1',
    });

    expect(result.records).toEqual([]);
    expect(result.pagination.total_items).toBe(0);
  });
});
