import { describe, expect, it } from 'vitest';
import { dashboardRoutes, findDashboardRoute } from './index.js';

describe('dashboard route registry', () => {
  it('registers the dashboard pages required for W06', () => {
    expect(dashboardRoutes.map(({ path }) => path)).toEqual([
      '/',
      '/environments',
      '/nodes',
      '/containers',
      '/services',
      '/alerts',
    ]);
  });

  it('resolves resource route aliases and returns null for unknown paths', () => {
    expect(findDashboardRoute('/hosts')?.path).toBe('/nodes');
    expect(findDashboardRoute('/instances')?.path).toBe('/containers');
    expect(findDashboardRoute('/incidents')?.path).toBe('/alerts');
    expect(findDashboardRoute('/missing')).toBeNull();
  });
});
