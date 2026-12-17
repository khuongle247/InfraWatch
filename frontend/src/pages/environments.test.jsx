import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Environments from './Environments.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';

describe('Environments & Topology page', () => {
  it('renders inside the shared dashboard and exposes its loading state', () => {
    const markup = renderToStaticMarkup(
      <EnvironmentFilterProvider>
        <Environments />
      </EnvironmentFilterProvider>,
    );

    expect(markup).toContain('IF-016 · W07');
    expect(markup).toContain('Loading environments and topology...');
    expect(markup).toContain('href="#/environments"');
  });
});
