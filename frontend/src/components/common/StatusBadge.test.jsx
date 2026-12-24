import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import StatusBadge from './StatusBadge.jsx';

describe('StatusBadge dashboard health states', () => {
  it.each([
    ['UP', 'iw-state--up'],
    ['HEALTHY', 'iw-state--up'],
    ['DOWN', 'iw-state--down'],
    ['UNKNOWN', 'iw-state--unknown'],
    ['UNAVAILABLE', 'iw-state--unknown'],
    ['WARNING', 'iw-state--warning'],
    ['CRITICAL', 'iw-state--critical'],
  ])('styles %s as %s', (state, className) => {
    const markup = renderToStaticMarkup(<StatusBadge state={state} />);
    expect(markup).toContain(className);
    expect(markup).toContain(state);
  });
});
