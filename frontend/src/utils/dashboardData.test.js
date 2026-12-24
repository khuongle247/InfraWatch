import { describe, expect, it } from 'vitest';
import {
  normalizeAlertRecord,
  normalizeContainerRecord,
  normalizeDashboardSeverity,
  normalizeDashboardStatus,
  normalizeDashboardTimestamp,
  normalizeEnvironmentRecord,
  normalizeMonitoringRecord,
  normalizeNodeRecord,
  normalizeServiceRecord,
} from './dashboardData.js';

describe('dashboard data normalization', () => {
  it('normalizes environment summaries and derives status only from complete API counts', () => {
    expect(normalizeEnvironmentRecord({
      id: 'env-1',
      name: 'Cloud QA',
      type: 'cloud',
      description: '  Test environment ',
      node_counts: { total: 3, up: 1, down: 0, unknown: 2 },
      created_at: '2026-12-23T09:15:55.762194Z',
      metadata: { provider: 'lab' },
    })).toMatchObject({
      id: 'env-1',
      name: 'Cloud QA',
      type: 'CLOUD',
      description: 'Test environment',
      status: 'WARNING',
      nodeCounts: { total: 3, up: 1, down: 0, unknown: 2 },
      createdAt: '2026-12-23T09:15:55.762Z',
      updatedAt: null,
      metadata: { provider: 'lab' },
    });
    expect(normalizeEnvironmentRecord({ node_counts: { total: 1, up: 0, down: 0 } }))
      .toMatchObject({ status: 'UNKNOWN', nodeCounts: null, type: 'UNKNOWN' });
  });

  it('normalizes node identity, status, metrics and optional timestamps without treating null as healthy', () => {
    expect(normalizeNodeRecord({
      id: 'node-uuid',
      node_id: 'edge-01',
      hostname: 'edge-01.local',
      ip_address: '192.0.2.10',
      environment_id: 'env-1',
      env_type: 'ON_PREM',
      status: 'up',
      provider: null,
      latest_metrics: {
        cpu_usage_percent: 0,
        memory_usage_percent: null,
        collected_at: 'bad timestamp',
      },
      last_seen_at: null,
      labels: { zone: 'west', invalid: 2 },
      tags: [{ tag_key: 'team', tag_value: 'platform' }, null],
    })).toMatchObject({
      id: 'node-uuid',
      nodeId: 'edge-01',
      ipAddress: '192.0.2.10',
      environmentId: 'env-1',
      environmentType: 'ON_PREM',
      status: 'UP',
      provider: null,
      latestMetrics: { cpu_usage_percent: 0, memory_usage_percent: null, collectedAt: null },
      lastSeenAt: null,
      labels: { zone: 'west' },
      tags: [{ tagKey: 'team', tagValue: 'platform' }],
    });
    expect(normalizeNodeRecord({ status: null }).status).toBe('UNKNOWN');
  });

  it('normalizes containers and their nested node relationship', () => {
    expect(normalizeContainerRecord({
      id: 'container-uuid',
      runtime_id: 'runtime-1',
      name: 'api',
      image: null,
      node_id: 'node-uuid',
      status: 'running',
      started_at: null,
      latest_metrics: { cpu_usage_percent: 0, memory_usage_bytes: 0 },
      node: { id: 'node-uuid', node_id: 'edge-01', hostname: 'edge-01', status: 'UNKNOWN' },
    })).toMatchObject({
      id: 'container-uuid',
      runtimeId: 'runtime-1',
      image: null,
      nodeId: 'node-uuid',
      status: 'RUNNING',
      startedAt: null,
      latestMetrics: { cpu_usage_percent: 0, memory_usage_bytes: 0 },
      node: { id: 'node-uuid', nodeId: 'edge-01', status: 'UNKNOWN' },
    });
    expect(normalizeContainerRecord({}).status).toBe('UNKNOWN');
  });

  it('normalizes service fields and nested relationships while preserving null health metadata', () => {
    expect(normalizeServiceRecord({
      id: 'service-uuid',
      name: 'Inventory API',
      protocol: 'http',
      endpoint_url: null,
      environment_id: 'env-1',
      status: 'degraded',
      is_monitored: true,
      open_alert_count: null,
      nodes: [{ id: 'node-uuid', node_id: 'edge-01', status: 'UP' }],
      containers: [],
      alerts: [{
        id: 'alert-uuid',
        fingerprint: 'alert-fingerprint',
        alertname: 'EndpointUnavailable',
        severity: 'critical',
        status: 'firing',
        starts_at: '2026-12-24T05:00:00Z',
      }],
    })).toMatchObject({
      id: 'service-uuid',
      name: 'Inventory API',
      protocol: 'HTTP',
      endpointUrl: null,
      status: 'DEGRADED',
      isMonitored: true,
      openAlertCount: null,
      nodes: [{ id: 'node-uuid', nodeId: 'edge-01', status: 'UP' }],
      containers: [],
      alerts: [{
        id: 'alert-fingerprint',
        name: 'EndpointUnavailable',
        severity: 'CRITICAL',
        state: 'FIRING',
        startsAt: '2026-12-24T05:00:00.000Z',
      }],
    });
  });

  it('normalizes alert identity, severity, source, timestamps and absent fields', () => {
    expect(normalizeAlertRecord({
      fingerprint: 'abc123',
      alertname: 'NodeDown',
      severity: 'critical',
      state: 'firing',
      instance: 'edge-01',
      summary: 'Node is down',
      description: null,
      starts_at: '2026-12-24T05:00:00Z',
      labels: { alertname: 'NodeDown' },
      annotations: null,
      inhibited_by: ['parent-alert', 2],
    })).toMatchObject({
      id: 'abc123',
      name: 'NodeDown',
      severity: 'CRITICAL',
      state: 'FIRING',
      source: 'edge-01',
      startsAt: '2026-12-24T05:00:00.000Z',
      description: null,
      labels: { alertname: 'NodeDown' },
      annotations: {},
      inhibitedBy: ['parent-alert'],
    });
  });

  it('handles empty, missing, null, malformed and unknown values safely', () => {
    expect(normalizeMonitoringRecord('nodes', null)).toMatchObject({
      id: null,
      nodeId: null,
      hostname: null,
      status: 'UNKNOWN',
      latestMetrics: null,
    });
    expect(normalizeMonitoringRecord('containers', { latest_metrics: [] }).latestMetrics).toBeNull();
    expect(normalizeMonitoringRecord('services', { nodes: {}, containers: null }))
      .toMatchObject({ nodes: null, containers: null, status: 'UNKNOWN' });
    expect(normalizeMonitoringRecord('alerts', {
      severity: 'urgent',
      state: 'unknown-new-state',
      starts_at: 'not-a-date',
    })).toMatchObject({
      severity: 'UNKNOWN',
      state: 'UNKNOWN',
      startsAt: null,
    });
    expect(normalizeDashboardStatus(null)).toBe('UNKNOWN');
    expect(normalizeDashboardStatus('healthy')).toBe('HEALTHY');
    expect(normalizeDashboardStatus('not-a-status')).toBe('UNKNOWN');
    expect(normalizeDashboardSeverity(undefined)).toBe('UNKNOWN');
    expect(normalizeDashboardTimestamp(undefined)).toBeNull();
    expect(normalizeDashboardTimestamp(1735000000)).toBeNull();
  });

  it('rejects unknown resource normalizers without masking the programmer error', () => {
    expect(() => normalizeMonitoringRecord('incidents', {}))
      .toThrow('Unsupported monitoring resource "incidents".');
  });
});
