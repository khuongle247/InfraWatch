import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EnvironmentFilterProvider } from '../../contexts/EnvironmentFilterContext.jsx';
import ApiInventoryView from './ApiInventoryView.jsx';
import useMonitoringInventory from '../../hooks/useMonitoringInventory.js';

vi.mock('../../hooks/useMonitoringInventory.js', () => ({
  default: vi.fn(),
}));

function renderPage(environment = 'all', resource = 'nodes') {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider initialEnvironment={environment}>
      <ApiInventoryView resource={resource} environment={environment} />
    </EnvironmentFilterProvider>,
  );
}

describe('API inventory screen', () => {
  beforeEach(() => {
    vi.mocked(useMonitoringInventory).mockReturnValue({
      status: 'success',
      configured: true,
      data: {
        records: [{
          id: 'node-uuid',
          nodeId: 'node-app-01',
          hostname: 'app-01',
          ipAddress: '192.0.2.10',
          status: 'UP',
          latestMetrics: {
            cpu_usage_percent: 36.5,
            memory_usage_percent: null,
            collectedAt: null,
          },
        }],
        pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        warnings: [{ code: 'PARTIAL', message: 'Memory metric is unavailable.' }],
      },
      error: null,
      reload: vi.fn(),
    });
  });

  it('renders Backend inventory and its partial-data warning, without demo records', () => {
    const markup = renderPage('cloud');

    expect(useMonitoringInventory).toHaveBeenLastCalledWith('nodes', expect.objectContaining({
      environment: 'cloud',
      page: 1,
      pageSize: 20,
    }));
    expect(markup).toContain('BACKEND API');
    expect(markup).not.toContain('DEMO · MOCK DATA');
    expect(markup).toContain('node-app-01');
    expect(markup).toContain('Memory metric is unavailable.');
    expect(markup).toContain('36.5%');
    expect(markup).not.toContain('DEMO / MOCK DATA');
  });

  it('renders normalized container fields and its nested node relationship', () => {
    vi.mocked(useMonitoringInventory).mockReturnValue({
      status: 'success',
      configured: true,
      data: {
        records: [{
          id: 'container-uuid',
          name: 'worker-a',
          image: 'registry.example/worker:v1',
          nodeId: 'node-uuid',
          node: { nodeId: 'node-a', hostname: 'node-a' },
          status: 'RUNNING',
          latestMetrics: null,
        }],
        pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
        warnings: [],
      },
      error: null,
      reload: vi.fn(),
    });

    const markup = renderPage('all', 'containers');

    expect(markup).toContain('worker-a');
    expect(markup).toContain('registry.example/worker:v1');
    expect(markup).toContain('node-a');
    expect(markup).toContain('RUNNING');
  });

  it('renders API failures explicitly rather than hiding them with demo inventory', () => {
    vi.mocked(useMonitoringInventory).mockReturnValue({
      status: 'error',
      configured: true,
      data: null,
      error: new Error('Backend is unreachable.'),
      reload: vi.fn(),
    });

    const markup = renderPage();

    expect(markup).toContain('Backend is unreachable.');
    expect(markup).not.toContain('lab-core-01');
  });
});
