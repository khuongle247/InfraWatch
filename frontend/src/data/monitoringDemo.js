export const HOSTS = [
  { id: 'lab-core-01', node_id: 'monitoring-vm-01', environment: 'local', site: 'lab-site-01', cluster: 'infrawatch-lab', instance: 'node-exporter:9100', ip: '192.0.2.11', role: 'Monitoring stack', cpu: 38, memory: 62, disk: 54, network: 42, uptime: '24d 07h 12m', state: 'UP', zone: 'Lab / Local' },
  { id: 'lab-app-02', node_id: 'cloud-instance-01', environment: 'cloud', site: 'lab-site-01', cluster: 'infrawatch-lab', instance: 'cloud-instance-01:9100', provider: 'vmware-lab', region: 'lab-region-01', zone: 'lab-zone-01', simulation: true, ip: '192.0.2.24', role: 'Cloud simulation · app', cpu: 76, memory: 71, disk: 58, network: 84, uptime: '12d 04h 18m', state: 'UP' },
  { id: 'lab-db-01', node_id: 'cloud-instance-02', environment: 'cloud', site: 'lab-site-01', cluster: 'infrawatch-lab', instance: 'cloud-instance-02:9100', provider: 'vmware-lab', region: 'lab-region-01', zone: 'lab-zone-02', simulation: true, ip: '198.51.100.12', role: 'Cloud simulation · database', cpu: 44, memory: 58, disk: 68, network: 37, uptime: '31d 02h 45m', state: 'UP' },
  { id: 'lab-node-03', node_id: 'dc-node-01', environment: 'dc', site: 'lab-site-01', cluster: 'infrawatch-lab', rack: 'rack-sim-01', provider: 'vmware-lab', simulation: true, instance: 'dc-node-01:9100', ip: '203.0.113.18', role: 'Data Center · node 01', cpu: 31, memory: 49, disk: 42, network: 29, uptime: '08d 19h 06m', state: 'UP', zone: 'Lab / Rack 01' },
  { id: 'lab-edge-01', node_id: 'dc-node-02', environment: 'dc', site: 'lab-site-01', cluster: 'infrawatch-lab', rack: 'rack-sim-02', provider: 'vmware-lab', simulation: true, instance: 'dc-node-02:9100', ip: '203.0.113.25', role: 'Data Center · node 02', cpu: null, memory: null, disk: null, network: null, uptime: '—', state: 'DOWN', zone: 'Lab / Rack 02' },
];

function withHostMetadata(items, hostField = 'host') {
  return items.map((item) => {
    const host = HOSTS.find((candidate) => candidate.id === item[hostField]);
    if (!host) throw new Error(`Unknown demo host "${item[hostField]}" in monitoring data.`);

    return {
      ...item,
      environment: host.environment,
      site: host.site,
      cluster: host.cluster,
      node_id: host.node_id,
      ...(host.provider && { provider: host.provider }),
      ...(host.region && { region: host.region }),
      ...(host.zone && { zone: host.zone }),
      ...(host.rack && { rack: host.rack }),
      ...(host.simulation !== undefined && { simulation: host.simulation }),
    };
  });
}

export const ALERTS = withHostMetadata([
  { title: 'CPU vượt ngưỡng cảnh báo', host: 'lab-app-02', severity: 'WARNING', state: 'FIRING', when: '2 phút trước', icon: 'cpu' },
  { title: 'Mất kết nối đến máy chủ', host: 'lab-edge-01', severity: 'CRITICAL', state: 'FIRING', when: '12 phút trước', icon: 'activity' },
  { title: 'Memory usage đã phục hồi', host: 'lab-core-01', severity: 'INFO', state: 'RESOLVED', when: '34 phút trước', icon: 'check' },
]);

export const CONTAINERS = withHostMetadata([
  { id: 'a91f4c20e1b8', name: 'infrawatch-prometheus', image: 'prom/prometheus:v2.52.0', host: 'lab-core-01', state: 'Running', cpu: 18, memory: 62, networkRx: '12.8 MB/s', networkTx: '4.2 MB/s', ports: '9090:9090', uptime: '6d 04h 12m', restarts: 0 },
  { id: 'b6d02f13a975', name: 'infrawatch-grafana', image: 'grafana/grafana:10.4.0', host: 'lab-core-01', state: 'Running', cpu: 24, memory: 71, networkRx: '4.1 MB/s', networkTx: '8.7 MB/s', ports: '3000:3000', uptime: '6d 04h 10m', restarts: 1 },
  { id: 'c8a134de49f2', name: 'infrawatch-alertmanager', image: 'prom/alertmanager:v0.27.0', host: 'lab-app-02', state: 'Running', cpu: 12, memory: 46, networkRx: '1.2 MB/s', networkTx: '2.6 MB/s', ports: '9093:9093', uptime: '2d 18h 32m', restarts: 3 },
  { id: 'd2e75b91c603', name: 'node-exporter', image: 'prom/node-exporter:v1.8.0', host: 'lab-node-03', state: 'Running', cpu: 7, memory: 18, networkRx: '640 KB/s', networkTx: '390 KB/s', ports: '9100:9100', uptime: '8d 19h 06m', restarts: 0 },
  { id: 'e3f09a624b17', name: 'cadvisor', image: 'gcr.io/cadvisor/cadvisor:v0.49.1', host: 'lab-edge-01', state: 'Stopped', cpu: null, memory: null, networkRx: '—', networkTx: '—', ports: '8080:8080', uptime: '—', restarts: 2 },
]);

export const SERVICES = withHostMetadata([
  { id: 'prometheus', service_name: 'infrawatch-prometheus', name: 'Prometheus', category: 'Metrics & time-series', host: 'lab-core-01', endpoint: 'http://prometheus:9090/-/healthy', protocol: 'HTTP · :9090', uptime: '99.98% · demo', latency: '42 ms', requests: '128', state: 'UP', icon: 'activity', description: 'Metrics collection and time-series query service.', dependencies: ['node-exporter', 'cAdvisor'] },
  { id: 'grafana', service_name: 'infrawatch-grafana', name: 'Grafana', category: 'Visualization', host: 'lab-core-01', endpoint: 'http://grafana:3000/api/health', protocol: 'HTTP · :3000', uptime: '99.91% · demo', latency: '86 ms', requests: '74', state: 'UP', icon: 'dashboard', description: 'Deep technical metric analysis and drill-down; not a replacement for the React operational dashboard.', dependencies: ['Prometheus'] },
  { id: 'alertmanager', service_name: 'infrawatch-alertmanager', name: 'Alertmanager', category: 'Alert routing', host: 'lab-app-02', endpoint: 'http://alertmanager:9093/-/healthy', protocol: 'HTTP · :9093', uptime: '98.42% · demo', latency: '214 ms', requests: '19', state: 'DEGRADED', icon: 'bell', description: 'Grouping and routing of illustrative monitoring alerts.', dependencies: ['Prometheus'] },
  { id: 'node-exporter', service_name: 'node-exporter', name: 'Node Exporter', category: 'Host metrics', host: 'lab-node-03', endpoint: 'http://node-exporter:9100/metrics', protocol: 'HTTP · :9100', uptime: '99.99% · demo', latency: '18 ms', requests: '312', state: 'UP', icon: 'server', description: 'Operating system metrics endpoint shown for the prototype.', dependencies: [] },
  { id: 'cadvisor', service_name: 'cadvisor', name: 'cAdvisor', category: 'Container metrics', host: 'lab-edge-01', endpoint: 'http://cadvisor:8080/healthz', protocol: 'HTTP · :8080', uptime: '—', latency: '—', requests: '—', state: 'DOWN', icon: 'box', description: 'Container metrics service is unavailable in this illustrative sample.', dependencies: ['Docker Engine'] },
]);

export const ALERT_EVENTS = withHostMetadata([
  { id: 'evt-2026-041', title: 'Host CPU usage vượt ngưỡng', source: 'lab-app-02', host: 'lab-app-02', group: 'Host resources', severity: 'CRITICAL', state: 'FIRING', icon: 'cpu', when: '2 phút trước', startedAt: '24/11/2026 · 14:02', duration: '12 phút', owner: 'Platform Operations', summary: 'CPU utilization mẫu đang ở mức 92%, vượt ngưỡng minh họa 85%.', description: 'Sự kiện mô phỏng được tạo để minh họa thứ tự ưu tiên và ngữ cảnh xử lý. Chưa có query Prometheus hoặc ngưỡng production được xác nhận.' },
  { id: 'evt-2026-040', title: 'Container restart count tăng', source: 'infrawatch-alertmanager', host: 'lab-app-02', group: 'Container health', severity: 'WARNING', state: 'INHIBITED', icon: 'box', when: '18 phút trước', startedAt: '24/11/2026 · 13:46', duration: '18 phút', owner: 'Platform Operations', summary: 'Container mẫu đã khởi động lại 3 lần trong khoảng theo dõi.', description: 'Trạng thái Inhibited chỉ là dữ liệu minh họa; Alertmanager chưa được kết nối trong prototype.' },
  { id: 'evt-2026-039', title: 'Memory pressure trên máy chủ', source: 'lab-db-01', host: 'lab-db-01', group: 'Host resources', severity: 'WARNING', state: 'FIRING', icon: 'memory', when: '34 phút trước', startedAt: '24/11/2026 · 13:30', duration: '34 phút', owner: 'Database Operations', summary: 'Bộ nhớ sử dụng mẫu đã đạt 78% trên lab-db-01.', description: 'Chỉ số và thời điểm là mock data phục vụ phác thảo giao diện; không phản ánh telemetry đang thu thập.' },
  { id: 'evt-2026-038', title: 'Exporter scrape được phục hồi', source: 'lab-node-03', host: 'lab-node-03', group: 'Service health', severity: 'INFO', state: 'RESOLVED', icon: 'check', when: '1 giờ trước', startedAt: '24/11/2026 · 12:41', duration: '6 phút', owner: 'Platform Operations', summary: 'Dữ liệu mẫu ghi nhận exporter đã phản hồi trở lại.', description: 'Sự kiện Resolved dùng để thể hiện lịch sử khôi phục trong danh sách cảnh báo.' },
  { id: 'evt-2026-037', title: 'Container cAdvisor không khả dụng', source: 'lab-edge-01', host: 'lab-edge-01', group: 'Container health', severity: 'WARNING', state: 'FIRING', icon: 'activity', when: '2 giờ trước', startedAt: '24/11/2026 · 11:15', duration: '2 giờ', owner: 'Platform Operations', summary: 'cAdvisor được đánh dấu DOWN trong bộ dữ liệu demo.', description: 'Không có kết nối tới Docker hoặc cAdvisor. Trạng thái nhằm kiểm tra cách trình bày sự cố chưa được khôi phục.' },
]);

export const OVERVIEW_METRICS = [
  { title: 'CPU Usage', field: 'cpu', unit: '%', subtitle: 'Trung bình host có metrics', color: 'blue', icon: 'cpu' },
  { title: 'Memory Usage', field: 'memory', unit: '%', subtitle: 'Trung bình host có metrics', color: 'violet', icon: 'memory' },
  { title: 'Disk Usage', field: 'disk', unit: '%', subtitle: 'Trung bình host có metrics', color: 'mint', icon: 'database' },
  { title: 'Network I/O', field: 'network', unit: 'Mb/s', subtitle: 'Trung bình host có metrics · DEMO', color: 'amber', icon: 'network' },
];
