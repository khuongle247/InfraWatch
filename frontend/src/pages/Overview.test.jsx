import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Overview from './Overview.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';
import { HOSTS } from '../data/monitoringDemo.js';
import { filterByEnvironment } from '../utils/environments.js';
import { serializeDemoHostsCsv } from '../utils/demoHostsCsv.js';

describe('overview prototype snapshot', () => {
  it('shows scoped demo host-state counts without presenting an unqualified health score', () => {
    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider>
        <Overview />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('INFRASTRUCTURE SNAPSHOT');
    expect(markup).toContain('Live integrations are not connected');
    expect(markup).toContain('UP</span><b>04</b>');
    expect(markup).toContain('DOWN</span><b>01</b>');
    expect(markup).toContain('UNKNOWN</span><b>00</b>');
    expect(markup).toContain('Grafana');
    expect(markup).not.toContain('96.8');
  });

  it('limits Overview inventory and summaries to the selected environment', () => {
    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider initialEnvironment="cloud">
        <Overview />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('OPERATIONS OVERVIEW · CLOUD SIMULATION');
    expect(markup).toContain('lab-app-02');
    expect(markup).toContain('lab-db-01');
    expect(markup).not.toContain('lab-core-01');
    expect(markup).not.toContain('lab-node-03');
  });

  it('exports only the selected environment and leaves missing metrics blank', () => {
    const csv = serializeDemoHostsCsv(filterByEnvironment(HOSTS, 'dc'));

    expect(csv).toContain('"lab-node-03"');
    expect(csv).toContain('"lab-edge-01"');
    expect(csv).not.toContain('lab-app-02');
    expect(csv).not.toContain('"null"');
    expect(csv).not.toContain('"undefined"');
    expect(csv).toContain('"lab-edge-01","dc-node-02","dc","lab-site-01","","rack-sim-02","203.0.113.25","Data Center · node 02","","","DOWN"');
  });
});
