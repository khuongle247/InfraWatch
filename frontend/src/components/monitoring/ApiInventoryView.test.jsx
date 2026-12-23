import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EnvironmentFilterProvider } from '../../contexts/EnvironmentFilterContext.jsx';
import ApiInventoryView from './ApiInventoryView.jsx';
import useMonitoringInventory from '../../hooks/useMonitoringInventory.js';

vi.mock('../../hooks/useMonitoringInventory.js', () => ({
  default: vi.fn(),
}));

function renderPage(environment = 'all') {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider initialEnvironment={environment}>
      <ApiInventoryView resource="nodes" environment={environment} />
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
          node_id: 'node-app-01',
          hostname: 'app-01',
          ip_address: '192.0.2.10',
          status: 'UP',
          latest_metrics: {
            cpu_usage_percent: 36.5,
            memory_usage_percent: null,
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
