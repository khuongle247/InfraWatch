const COLUMNS = ['Host', 'Node ID', 'Environment', 'Site', 'Region', 'Rack', 'IP', 'Role', 'CPU (%)', 'Memory (%)', 'Status'];

export function serializeDemoHostsCsv(hosts) {
  const escapeCsv = (value) => `"${String(value).replaceAll('"', '""')}"`;
  const rows = [
    COLUMNS,
    ...hosts.map((host) => [
      host.id,
      host.node_id,
      host.environment,
      host.site,
      host.region ?? '',
      host.rack ?? '',
      host.ip,
      host.role,
      host.cpu ?? '',
      host.memory ?? '',
      host.state,
    ]),
  ];

  return rows.map((row) => row.map(escapeCsv).join(',')).join('\r\n');
}
