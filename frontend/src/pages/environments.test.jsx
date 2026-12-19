import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Environments from './Environments.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';
import useEnvironmentTopology from '../hooks/useEnvironmentTopology.js';

vi.mock('../hooks/useEnvironmentTopology.js', () => ({
  default: vi.fn(),
}));

describe('Environments & Topology page', () => {
  beforeEach(() => {
    vi.mocked(useEnvironmentTopology).mockReturnValue({
      status: 'loading',
      data: null,
      error: null,
      reload: vi.fn(),
    });
  });

  it('renders inside the shared dashboard and exposes its loading state', () => {
    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider>
        <Environments />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('IF-016');
    expect(markup).toContain('CONNECTING BACKEND');
    expect(markup).toContain('Loading environments and topology...');
    expect(markup).toContain('href="#/environments"');
  });

  it('shows the backend error without substituting demo data', () => {
    vi.mocked(useEnvironmentTopology).mockReturnValue({
      status: 'error',
      data: null,
      error: new Error('Unable to reach the API.'),
      reload: vi.fn(),
    });

    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider>
        <Environments />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('BACKEND API UNAVAILABLE');
    expect(markup).toContain('No demo fallback was substituted.');
    expect(markup).toContain('Unable to reach the API.');
  });

  it('renders an empty state when the API returns no environments', () => {
    vi.mocked(useEnvironmentTopology).mockReturnValue({
      status: 'success',
      data: { source: 'api', environments: [], warnings: [] },
      error: null,
      reload: vi.fn(),
    });

    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider>
        <Environments />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('BACKEND API');
    expect(markup).toContain('No environments match these filters');
    expect(markup).toContain('0 environments · 0 visible nodes');
  });
});
