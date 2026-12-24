import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EnvironmentFilterProvider } from '../../contexts/EnvironmentFilterContext.jsx';
import useMonitoringInventory from '../../hooks/useMonitoringInventory.js';
import useMonitoringOverview from '../../hooks/useMonitoringOverview.js';
import ServiceDashboard from './ServiceDashboard.jsx';

vi.mock('../../hooks/useMonitoringInventory.js', () => ({
  default: vi.fn(),
}));

vi.mock('../../hooks/useMonitoringOverview.js', () => ({
  default: vi.fn(),
}));

vi.mock('../../services/monitoringInventoryService.js', () => ({
  getMonitoringResourceConfig: () => ({
    searchLabel: 'name, endpoint_url',
    statuses: ['UP', 'DOWN', 'DEGRADED', 'UNKNOWN'],
    protocols: ['HTTP', 'HTTPS', 'TCP', 'GRPC'],
    sorts: ['name', 'status', 'created_at'],
  }),
  loadMonitoringResourceDetail: vi.fn(),
}));

function renderDashboard(environment = 'cloud') {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider initialEnvironment={environment}>
      <ServiceDashboard />
    </EnvironmentFilterProvider>,
  );
}

function inventoryState(overrides = {}) {
  return {
    status: 'success',
    configured: true,
    data: {
      records: [{
        id: 'service-uuid',
        name: 'Checkout API',
        protocol: 'HTTPS',
        endpointUrl: 'https://checkout.example.test/health',
        description: 'Payment service',
        environmentId: 'environment-uuid',
        status: 'UNKNOWN',
        isMonitored: true,
        openAlertCount: null,
        nodes: [{
          id: 'node-uuid',
          nodeId: 'node-a',
          hostname: 'node-a',
          status: 'UNKNOWN',
        }],
        containers: [],
        alerts: [{
          id: 'alert-fingerprint',
          name: 'EndpointUnavailable',
          severity: 'CRITICAL',
          state: 'FIRING',
          summary: 'Probe data unavailable',
        }],
      }],
      pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
      warnings: [],
    },
    error: null,
    reload: vi.fn(),
    ...overrides,
  };
}

describe('service dashboard', () => {
  beforeEach(() => {
    vi.mocked(useMonitoringInventory).mockReturnValue(inventoryState());
    vi.mocked(useMonitoringOverview).mockReturnValue({
      status: 'success',
      data: {
        services: { total: 5, up: 0, down: 0, degraded: 0, unknown: 5 },
      },
      error: null,
      warnings: [],
      reload: vi.fn(),
    });
  });

  it('renders API-backed summary, service records and monitoring-unavailable states without demo values', () => {
    const markup = renderDashboard();

    expect(useMonitoringOverview).toHaveBeenLastCalledWith('cloud');
    expect(useMonitoringInventory).toHaveBeenLastCalledWith('services', expect.objectContaining({
      environment: 'cloud',
      query: '',
      status: 'all',
      protocol: 'all',
      sort: 'name',
      page: 1,
      pageSize: 20,
    }));
    expect(markup).toContain('5');
    expect(markup).toContain('Checkout API');
    expect(markup).toContain('https://checkout.example.test/health');
    expect(markup).toContain('UNKNOWN');
    expect(markup).toContain('FIRING');
    expect(markup).toContain('CRITICAL');
    expect(markup).toContain('Trạng thái dịch vụ chưa được xác minh');
    expect(markup).toContain('Backend chưa có dữ liệu probe');
    expect(markup).toContain('EndpointUnavailable');
    expect(markup).not.toContain('DEMO / MOCK DATA');
    expect(markup).not.toContain('24/11/2026');
  });

  it('provides API-capable status, protocol, sort and pagination controls', () => {
    const markup = renderDashboard();

    expect(markup).toContain('Lọc trạng thái dịch vụ');
    expect(markup).toContain('Lọc giao thức');
    expect(markup).toContain('Sắp xếp dịch vụ');
    expect(markup).toContain('created_at');
    expect(markup).toContain('Trước');
    expect(markup).toContain('Sau');
  });

  it('renders loading, empty, API error and unconfigured states without substituting mock records', () => {
    vi.mocked(useMonitoringInventory).mockReturnValue(inventoryState({
      status: 'loading',
      data: null,
    }));
    expect(renderDashboard()).toContain('Đang tải dịch vụ từ Backend');

    vi.mocked(useMonitoringInventory).mockReturnValue(inventoryState({
      data: {
        records: [],
        pagination: { page: 1, page_size: 20, total_items: 0, total_pages: 0 },
        warnings: [],
      },
    }));
    const emptyMarkup = renderDashboard();
    expect(emptyMarkup).toContain('Chưa có dịch vụ');
    expect(emptyMarkup).not.toContain('Checkout API');

    vi.mocked(useMonitoringInventory).mockReturnValue(inventoryState({
      status: 'error',
      data: null,
      error: new Error('Backend timed out.'),
    }));
    const errorMarkup = renderDashboard();
    expect(errorMarkup).toContain('Backend timed out.');
    expect(errorMarkup).not.toContain('Checkout API');

    vi.mocked(useMonitoringInventory).mockReturnValue(inventoryState({
      status: 'disabled',
      configured: false,
      data: null,
    }));
    const disabledMarkup = renderDashboard();
    expect(disabledMarkup).toContain('VITE_API_BASE_URL chưa được cấu hình');
    expect(disabledMarkup).not.toContain('Checkout API');
    expect(disabledMarkup).not.toContain('DEMO / MOCK DATA');
  });
});
