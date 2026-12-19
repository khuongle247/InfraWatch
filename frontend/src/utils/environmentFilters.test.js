import { describe, expect, it } from 'vitest';
import {
  filterEnvironmentInventory,
  filterEnvironmentNodes,
  filterEnvironments,
} from './environmentFilters.js';

const inventory = [
  {
    id: 'local',
    name: 'Local Lab',
    description: 'Monitoring VM',
    type: 'ON_PREM',
    kind: 'local',
    status: 'UP',
    metadata: {},
    nodes: [{
      id: 'local-node',
      nodeId: 'monitoring-vm-01',
      hostname: 'monitoring-vm-01',
      status: 'UP',
      services: [{ name: 'Prometheus' }],
    }],
  },
  {
    id: 'cloud',
    name: 'Cloud Simulation',
    description: 'Logical instance lab',
    type: 'CLOUD',
    kind: 'cloud',
    status: 'WARNING',
    metadata: { provider: 'lab-provider', region: 'lab-region' },
    nodes: [
      {
        id: 'cloud-up',
        nodeId: 'cloud-instance-01',
        hostname: 'cloud-01',
        status: 'UP',
        services: [{ name: 'API service' }],
      },
      {
        id: 'cloud-down',
        nodeId: 'cloud-instance-02',
        hostname: 'cloud-02',
        status: 'DOWN',
        services: [],
      },
    ],
  },
];

describe('environment topology filters', () => {
  it('filters environment groups and includes environments whose nodes match status', () => {
    expect(filterEnvironments(inventory, 'cloud').map(({ id }) => id)).toEqual(['cloud']);
    expect(filterEnvironments(inventory, 'all', 'DOWN').map(({ id }) => id)).toEqual(['cloud']);
  });

  it('filters visible nodes by status and searches metadata, nodes, and services', () => {
    expect(filterEnvironmentNodes(inventory[1], '', 'DOWN').map(({ id }) => id)).toEqual(['cloud-down']);
    expect(filterEnvironments(inventory, 'all', 'all', 'api service').map(({ id }) => id)).toEqual(['cloud']);
    expect(filterEnvironments(inventory, 'all', 'all', 'LAB-REGION').map(({ id }) => id)).toEqual(['cloud']);
  });

  it('matches environment-level searches while retaining all matching topology nodes', () => {
    expect(filterEnvironmentNodes(inventory[1], 'cloud simulation').map(({ id }) => id))
      .toEqual(['cloud-up', 'cloud-down']);
  });

  it('keeps overview counts and aggregate health consistent with filtered topology nodes', () => {
    const filtered = filterEnvironmentInventory(inventory, 'all', 'DOWN');

    expect(filtered).toHaveLength(1);
    expect(filtered[0]).toMatchObject({
      id: 'cloud',
      status: 'DOWN',
      nodeCounts: { total: 1, up: 0, down: 1, unknown: 0 },
      nodes: [{ id: 'cloud-down' }],
    });
  });
});
