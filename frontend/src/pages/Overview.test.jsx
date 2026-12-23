import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Overview from './Overview.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';
import { HOSTS } from '../data/monitoringDemo.js';
import { filterByEnvironment } from '../utils/environments.js';
import { serializeDemoHostsCsv } from '../utils/demoHostsCsv.js';
import useMonitoringOverview from '../hooks/useMonitoringOverview.js';

vi.mock('../hooks/useMonitoringOverview.js', () => ({
  default: vi.fn(),
}));

const apiOverview = {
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
    alertmanager: { status: 'UP', latency_ms: 10, error: null },
  },
};

function renderOverview(initialEnvironment = 'all') {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider initialEnvironment={initialEnvironment}>
      <Overview />
    </EnvironmentFilterProvider>,
  );
}

describe('overview dashboard API integration', () => {
  beforeEach(() => {
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'success',
      data: apiOverview,
      warnings: [],
      error: null,
      reload: vi.fn(),
    });
  });

  it('shows live API summary counts and keeps detailed inventory identified as demo', () => {
    const markup = renderOverview();

    expect(markup).toContain('BACKEND API');
    expect(markup).toContain('aria-label="Backend node summary, 24 nodes"');
    expect(markup).toContain('22 nodes UP');
    expect(markup).toContain('1 nodes DOWN');
    expect(markup).toContain('3 alerts FIRING');
    expect(markup).toContain('Backend average across monitored nodes');
    expect(markup).toContain('aria-label="Backend inventory summary"');
    expect(markup).toContain('Tổng containers');
    expect(markup).toContain('82');
    expect(markup).toContain('Tổng services');
    expect(markup).toContain('Incidents đang mở');
    expect(markup).toContain('HOST INVENTORY / DEMO');
    expect(markup).toContain('OPERATIONS FEED / DEMO');
    expect(markup).toContain('Grafana');
    expect(markup).not.toContain('96.8');
  });

  it('requests a summary scoped to the dashboard environment filter', () => {
    renderOverview('cloud');

    expect(useMonitoringOverview).toHaveBeenLastCalledWith('cloud');
  });

  it('shows API failure without replacing unavailable summary values with demo counts', () => {
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'error',
      data: null,
      warnings: [],
      error: new Error('Unable to reach the API.'),
      reload: vi.fn(),
    });

    const markup = renderOverview();

    expect(markup).toContain('BACKEND API UNAVAILABLE');
    expect(markup).toContain('Unable to reach the API.');
    expect(markup).toContain('Backend node summary, unavailable nodes');
    expect(markup).not.toContain('nodes UP</span><b>04</b>');
    expect(markup).toContain('UNAVAILABLE');
  });

  it('shows a loading state instead of prior or demo summary values', () => {
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'loading',
      data: null,
      warnings: [],
      error: null,
      reload: vi.fn(),
    });

    const markup = renderOverview();

    expect(markup).toContain('CONNECTING BACKEND');
    expect(markup).toContain('Backend node summary, unavailable nodes');
    expect(markup).not.toContain('22 nodes UP');
  });

  it('shows API source warnings while retaining the partial summary', () => {
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'success',
      data: apiOverview,
      warnings: [{ code: 'PROMETHEUS_UNAVAILABLE', message: 'Metrics are incomplete.' }],
      error: null,
      reload: vi.fn(),
    });

    expect(renderOverview()).toContain('Metrics are incomplete.');
  });

  it('marks null resource metrics unavailable after a successful partial Backend response', () => {
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'success',
      data: {
        ...apiOverview,
        avg_resource_usage: null,
        data_sources: {
          ...apiOverview.data_sources,
          prometheus: {
            status: 'DOWN',
            latency_ms: 3000,
            error: 'Prometheus is unavailable.',
          },
        },
      },
      warnings: [],
      error: null,
      reload: vi.fn(),
    });

    const markup = renderOverview();

    expect(markup).toContain('UNAVAILABLE');
    expect(markup).toContain('Prometheus is unavailable.');
    expect(markup).not.toContain('LOADING');
  });

  it('limits detailed demo inventory to the selected environment', () => {
    const markup = renderOverview('cloud');

    expect(markup).toContain('OPERATIONS OVERVIEW · CLOUD SIMULATION');
    expect(markup).toContain('lab-app-02');
    expect(markup).toContain('lab-db-01');
    expect(markup).not.toContain('lab-core-01');
    expect(markup).not.toContain('lab-node-03');
  });

  it('exports only the selected environment and leaves missing demo metrics blank', () => {
    const csv = serializeDemoHostsCsv(filterByEnvironment(HOSTS, 'dc'));

    expect(csv).toContain('"lab-node-03"');
    expect(csv).toContain('"lab-edge-01"');
    expect(csv).not.toContain('lab-app-02');
    expect(csv).not.toContain('"null"');
    expect(csv).not.toContain('"undefined"');
    expect(csv).toContain('"lab-edge-01","dc-node-02","dc","lab-site-01","","rack-sim-02","203.0.113.25","Data Center · node 02","","","DOWN"');
  });
});
