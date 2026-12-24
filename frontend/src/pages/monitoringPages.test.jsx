import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Alerts from './Alerts.jsx';
import Containers from './Containers.jsx';
import Hosts from './Hosts.jsx';
import Services from './Services.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';
import { ALERT_EVENTS, ALERTS, CONTAINERS, HOSTS, SERVICES } from '../data/monitoringDemo.js';
import { filterByEnvironment } from '../utils/environments.js';

function renderWithEnvironment(Page, environment = 'all') {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider initialEnvironment={environment}>
      <Page />
    </EnvironmentFilterProvider>,
  );
}

describe('monitoring screen prototypes', () => {
  it('renders the container inventory, selected details, and route link', () => {
    const markup = renderWithEnvironment(Containers);

    expect(markup).toContain('DEMO / MOCK DATA');
    expect(markup).toContain('Giám sát <span>containers</span>');
    expect(markup).toContain('infrawatch-prometheus');
    expect(markup).toContain('href="#/containers"');
  });

  it('renders the service dashboard route without demo service records', () => {
    const markup = renderWithEnvironment(Services);

    expect(markup).toContain('Giám sát <span>dịch vụ</span>');
    expect(markup).toContain('href="#/services"');
    expect(markup).not.toContain('DEMO / MOCK DATA');
    expect(markup).not.toContain('Prometheus');
  });

  it('renders the alert event list, selected details, and route link', () => {
    const markup = renderWithEnvironment(Alerts);

    expect(markup).toContain('DEMO / MOCK DATA');
    expect(markup).toContain('Trung tâm <span>cảnh báo</span>');
    expect(markup).toContain('Host CPU usage vượt ngưỡng');
    expect(markup).toContain('href="#/alerts"');
  });

  it('uses the canonical 1 Local + 2 Cloud + 2 DC sample inventory', () => {
    expect(filterByEnvironment(HOSTS, 'local').map((host) => host.node_id)).toEqual(['monitoring-vm-01']);
    expect(filterByEnvironment(HOSTS, 'cloud').map((host) => host.node_id)).toEqual(['cloud-instance-01', 'cloud-instance-02']);
    expect(filterByEnvironment(HOSTS, 'dc').map((host) => host.node_id)).toEqual(['dc-node-01', 'dc-node-02']);
    expect(filterByEnvironment(HOSTS, 'all')).toHaveLength(5);
  });

  it('keeps Hosts, Containers, Services and Alerts scoped to the same selected environment', () => {
    const hostMarkup = renderWithEnvironment(Hosts, 'cloud');
    const containerMarkup = renderWithEnvironment(Containers, 'cloud');
    const serviceMarkup = renderWithEnvironment(Services, 'cloud');
    const alertMarkup = renderWithEnvironment(Alerts, 'cloud');

    expect(hostMarkup).toContain('lab-app-02');
    expect(hostMarkup).not.toContain('lab-core-01');
    expect(containerMarkup).toContain('infrawatch-alertmanager');
    expect(containerMarkup).not.toContain('infrawatch-prometheus');
    expect(serviceMarkup).not.toContain('DEMO / MOCK DATA');
    expect(serviceMarkup).not.toContain('Grafana');
    expect(alertMarkup).toContain('Container restart count tăng');
    expect(alertMarkup).not.toContain('Exporter scrape được phục hồi');
  });

  it('propagates host environment metadata to related demo records', () => {
    for (const records of [CONTAINERS, SERVICES, ALERTS, ALERT_EVENTS]) {
      expect(records.every((record) => ['local', 'cloud', 'dc'].includes(record.environment))).toBe(true);
    }

    expect(filterByEnvironment(ALERT_EVENTS, 'dc').every((alert) => alert.node_id.startsWith('dc-'))).toBe(true);
  });
});
