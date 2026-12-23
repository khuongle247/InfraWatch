import { describe, expect, it } from 'vitest';
import {
  initialMonitoringOverviewState,
  monitoringOverviewReducer,
} from './useMonitoringOverview.js';

describe('monitoring overview hook state', () => {
  it('moves from loading to a successful API result and retains warnings', () => {
    const data = {
      overview: { nodes: { total: 1, up: 1, down: 0, unknown: 0 } },
      warnings: [{ code: 'PROMETHEUS_UNAVAILABLE', message: 'Metrics are unavailable.' }],
    };

    expect(monitoringOverviewReducer(initialMonitoringOverviewState, {
      type: 'success',
      data,
    })).toEqual({
      status: 'success',
      data: data.overview,
      warnings: data.warnings,
      error: null,
    });
  });

  it('exposes API failures and clears stale data while loading or failing', () => {
    const stale = {
      status: 'success',
      data: { nodes: { total: 2 } },
      warnings: [],
      error: null,
    };

    expect(monitoringOverviewReducer(stale, { type: 'loading' })).toEqual(
      initialMonitoringOverviewState,
    );
    const error = new Error('Backend is unavailable.');
    expect(monitoringOverviewReducer(stale, { type: 'error', error })).toEqual({
      status: 'error',
      data: null,
      warnings: [],
      error,
    });
  });
});
