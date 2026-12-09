import assert from 'node:assert/strict';
import test from 'node:test';
import { dashboardRoutes, findDashboardRoute } from './index.js';

test('registers the dashboard pages required for W06', () => {
  assert.deepEqual(
    dashboardRoutes.map(({ path }) => path),
    ['/', '/environments', '/nodes', '/containers', '/services', '/alerts'],
  );
});

test('resolves resource route aliases and returns null for unknown paths', () => {
  assert.equal(findDashboardRoute('/hosts')?.path, '/nodes');
  assert.equal(findDashboardRoute('/instances')?.path, '/containers');
  assert.equal(findDashboardRoute('/incidents')?.path, '/alerts');
  assert.equal(findDashboardRoute('/missing'), null);
});
