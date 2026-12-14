export const dashboardRoutes = [
  { path: '/', label: 'Overview', page: 'overview' },
  { path: '/environments', label: 'Environments', page: 'environments' },
  { path: '/nodes', label: 'Hosts / Nodes', page: 'hosts', aliases: ['/hosts'] },
  {
    path: '/containers',
    label: 'Containers / Instances',
    page: 'containers',
    aliases: ['/instances'],
  },
  { path: '/services', label: 'Services', page: 'services' },
  { path: '/alerts', label: 'Alerts / Incidents', page: 'alerts', aliases: ['/incidents'] },
];

export function findDashboardRoute(path) {
  return dashboardRoutes.find(({ path: routePath, aliases = [] }) => (
    routePath === path || aliases.includes(path)
  )) ?? null;
}
