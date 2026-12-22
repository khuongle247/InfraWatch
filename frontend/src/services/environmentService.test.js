import { describe, expect, it } from 'vitest';
import {
  getEnvironmentStatus,
  loadEnvironmentTopology,
  normalizeEnvironmentInventory,
} from './environmentService.js';

describe('environment topology adapter', () => {
  it('uses the clearly identified logical demo inventory when no API URL is configured', async () => {
    const result = await loadEnvironmentTopology({ baseUrl: '' });

    expect(result.source).toBe('demo');
    expect(result.environments.map((environment) => environment.kind)).toEqual([
      'local',
      'cloud',
      'dc',
    ]);
    expect(result.environments.find(({ kind }) => kind === 'cloud').nodes).toHaveLength(2);
    expect(result.environments.find(({ kind }) => kind === 'dc').nodes).toHaveLength(2);
    expect(result.environments.every(({ isDemo }) => isDemo)).toBe(true);
  });

  it('maps the API hierarchy, preserves missing metadata, and attaches node services', () => {
    const environments = normalizeEnvironmentInventory({
      environments: [{
        id: 'cloud-1',
        name: 'Cloud QA',
        type: 'CLOUD',
        description: 'Simulation inventory',
      }],
      detailsById: {
        'cloud-1': {
          id: 'cloud-1',
          name: 'Cloud QA',
          type: 'CLOUD',
          metadata: { provider: 'lab-provider', region: 'ap-southeast-1' },
        },
      },
      nodesByEnvironmentId: {
        'cloud-1': [{
          id: 'node-1',
          node_id: 'cloud-instance-01',
          hostname: 'cloud-instance-01',
          environment_id: 'cloud-1',
          status: 'UP',
          provider: 'lab-provider',
          region: 'ap-southeast-1',
          dc: null,
          rack: null,
        }],
      },
      detailsByNodeId: {
        'node-1': {
          id: 'node-1',
          metadata: {},
        },
      },
      servicesByNodeId: {
        'node-1': [{ id: 'service-1', name: 'API service', status: 'UP' }],
      },
      groupingsByEnvironmentId: {
        'cloud-1': {
          group_by: 'provider_region',
          groups: [{
            provider: 'lab-provider',
            regions: [{
              region: 'ap-southeast-1',
              nodes: [{ id: 'node-1' }],
            }],
          }],
        },
      },
    });

    expect(environments[0].kind).toBe('cloud');
    expect(environments[0].status).toBe('UP');
    expect(environments[0].nodes[0]).toMatchObject({
      nodeId: 'cloud-instance-01',
      provider: 'lab-provider',
      region: 'ap-southeast-1',
      zone: null,
      services: [{ name: 'API service', status: 'UP' }],
    });
  });

  it('loads the documented environment, node, grouping and node-service endpoints', async () => {
    const requests = [];
    const responses = {
      '/environments?sort=name&page=1&page_size=100': {
        data: [{ id: 'dc-1', name: 'HCM Core DC', type: 'ON_PREM' }],
        meta: {
          pagination: { total_pages: 1 },
          warnings: [{ code: 'PROMETHEUS_UNAVAILABLE', message: 'Environment metrics are unavailable.' }],
        },
      },
      '/environments/dc-1': {
        data: {
          id: 'dc-1',
          name: 'HCM Core DC',
          type: 'ON_PREM',
          metadata: { dc: 'DC-HCM-01' },
        },
      },
      '/nodes?environment_id=dc-1&sort=node_id&page=1&page_size=100': {
        data: [{
          id: 'node-1',
          node_id: 'dc-node-01',
          hostname: 'dc-node-01',
          environment_id: 'dc-1',
          status: 'UNKNOWN',
          dc: 'DC-HCM-01',
          rack: 'RACK-A01',
        }],
        meta: {
          pagination: { total_pages: 1 },
          warnings: [{ code: 'NODE_STATUS_UNKNOWN', message: 'Node status is unknown.' }],
        },
      },
      '/nodes/grouped?environment_id=dc-1&group_by=dc_rack': {
        data: {
          group_by: 'dc_rack',
          groups: [{
            dc: 'DC-HCM-01',
            racks: [{
              rack: 'RACK-A01',
              nodes: [{ id: 'node-1' }],
            }],
          }],
        },
      },
      '/nodes/node-1': {
        data: { id: 'node-1', metadata: {} },
      },
      '/nodes/node-1/services?sort=name&page=1&page_size=100': {
        data: [{ id: 'service-1', name: 'Inventory API', status: 'UP' }],
        meta: { pagination: { total_pages: 1 } },
      },
    };
    const client = {
      async request(path) {
        requests.push(path);
        if (!(path in responses)) throw new Error(`Unexpected request: ${path}`);
        return responses[path];
      },
    };

    const result = await loadEnvironmentTopology({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
    });

    expect(result.source).toBe('api');
    expect(result.environments[0]).toMatchObject({
      kind: 'dc',
      status: 'UNKNOWN',
      nodes: [{
        nodeId: 'dc-node-01',
        site: 'DC-HCM-01',
        rack: 'RACK-A01',
        services: [{ name: 'Inventory API', status: 'UP' }],
      }],
    });
    expect(requests).toContain('/nodes/grouped?environment_id=dc-1&group_by=dc_rack');
    expect(requests).toContain('/nodes/node-1/services?sort=name&page=1&page_size=100');
    expect(result.warnings).toEqual(expect.arrayContaining([
      { code: 'PROMETHEUS_UNAVAILABLE', message: 'Environment metrics are unavailable.' },
      { code: 'NODE_STATUS_UNKNOWN', message: 'Node status is unknown.' },
    ]));
  });

  it('surfaces API errors instead of silently switching to mock content', async () => {
    const networkError = new Error('Backend is unavailable');
    const client = { request: async () => { throw networkError; } };

    await expect(loadEnvironmentTopology({
      client,
      baseUrl: 'http://localhost:8000/api/v1',
    })).rejects.toBe(networkError);
  });

  it('derives environment health only from explicit node status values', () => {
    expect(getEnvironmentStatus([])).toBe('UNKNOWN');
    expect(getEnvironmentStatus([{ status: 'UNKNOWN' }])).toBe('UNKNOWN');
    expect(getEnvironmentStatus([{ status: 'UP' }, { status: 'DOWN' }])).toBe('WARNING');
    expect(getEnvironmentStatus([{ status: 'DOWN' }, { status: 'DOWN' }])).toBe('DOWN');
  });
});
