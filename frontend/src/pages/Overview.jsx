import React, { useState } from 'react';
import DashboardLayout from '../layouts/DashboardLayout.jsx';
import Icon from '../components/common/Icon.jsx';
import MetricCard from '../components/common/MetricCard.jsx';
import StatusBadge from '../components/common/StatusBadge.jsx';
import SummaryStat from '../components/common/SummaryStat.jsx';
import { ALERTS, HOSTS, OVERVIEW_METRICS } from '../data/monitoringDemo.js';
import { useEnvironmentFilter } from '../contexts/EnvironmentFilterContext.jsx';
import { ENVIRONMENT_LABELS, filterByEnvironment } from '../utils/environments.js';
import { serializeDemoHostsCsv } from '../utils/demoHostsCsv.js';
import useMonitoringOverview from '../hooks/useMonitoringOverview.js';
import useMonitoringInventory from '../hooks/useMonitoringInventory.js';

function OverviewSnapshot({ nodes, status }) {
  const statuses = [
    { label: 'UP', className: 'mint' },
    { label: 'DOWN', className: 'rose' },
    { label: 'UNKNOWN', className: 'amber' },
  ].map((status) => ({
    ...status,
    count: nodes?.[status.label.toLowerCase()] ?? null,
  }));
  const total = nodes?.total ?? null;
  const sourceLabel = status === 'success'
    ? 'BACKEND API'
    : status === 'error'
      ? 'API UNAVAILABLE'
      : 'CONNECTING';

  return (
    <div
      className="iw-snapshot-console"
      aria-label={`Backend node summary, ${total ?? 'unavailable'} nodes`}
    >
      <div className="iw-snapshot-head">
        <span className="iw-snapshot-label"><Icon name="activity" size={15} /> INFRASTRUCTURE SNAPSHOT</span>
        <span className="iw-snapshot-tag">{sourceLabel}</span>
      </div>
      <div className="iw-snapshot-total">
        <strong>{total === null ? '—' : String(total).padStart(2, '0')}</strong>
        <span><b>nodes</b><small>theo tổng hợp Backend</small></span>
      </div>
      <div className="iw-snapshot-bar" aria-hidden="true">
        {statuses.map((status) => (
          <i
            className={status.className}
            key={status.label}
            style={{ width: `${total && status.count !== null ? (status.count / total) * 100 : 0}%` }}
          />
        ))}
      </div>
      <div className="iw-snapshot-legend">
        {statuses.map((status) => (
          <div key={status.label}>
            <span><i className={status.className} /> {status.label}</span>
            <b>{status.count === null ? '—' : String(status.count).padStart(2, '0')}</b>
          </div>
        ))}
      </div>
      <div className="iw-snapshot-sources">
        <span>DATA SOURCES</span>
        <strong><i /> {sourceLabel}</strong>
      </div>
    </div>
  );
}

function exportDemoCsv(hosts) {
  const blob = new Blob(['\uFEFF', serializeDemoHostsCsv(hosts)], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'infrawatch-demo-hosts.csv';
  link.click();
  URL.revokeObjectURL(url);
}

export default function Overview() {
  const [pulse, setPulse] = useState(0);
  const [search, setSearch] = useState('');
  const [lastRefresh, setLastRefresh] = useState('Chưa làm mới');
  const { environment } = useEnvironmentFilter();
  const overviewState = useMonitoringOverview(environment);
  const nodeInventoryState = useMonitoringInventory('nodes', {
    environment,
    query: search,
    pageSize: 5,
  });
  const alertInventoryState = useMonitoringInventory('alerts', {
    environment,
    pageSize: 5,
  });
  const { status, data: overview, warnings, error, reload } = overviewState;
  const apiConfigured = nodeInventoryState.configured;
  const inventoryWarnings = [
    ...(nodeInventoryState.data?.warnings ?? []),
    ...(alertInventoryState.data?.warnings ?? []),
  ];
  const environmentHosts = filterByEnvironment(HOSTS, environment);
  const environmentAlerts = filterByEnvironment(ALERTS, environment);
  const query = search.trim().toLowerCase();
  const filteredHosts = environmentHosts.filter((host) => (
    `${host.id} ${host.node_id} ${host.ip} ${host.role} ${host.site} ${host.state}`.toLowerCase().includes(query)
  ));
  const apiHosts = (nodeInventoryState.data?.records ?? []).map((host) => ({
    id: host.hostname ?? host.node_id ?? host.id,
    node_id: host.node_id,
    ip: host.ip_address,
    cpu: host.latest_metrics?.cpu_usage_percent ?? null,
    memory: host.latest_metrics?.memory_usage_percent ?? null,
    state: host.status,
  }));
  const apiAlerts = (alertInventoryState.data?.records ?? []).map((alert) => ({
    id: alert.fingerprint,
    title: alert.alertname,
    host: alert.instance,
    severity: alert.severity ?? 'UNKNOWN',
    state: alert.state,
    when: alert.starts_at ?? '—',
  }));
  const visibleHosts = apiConfigured ? apiHosts : filteredHosts;
  const visibleAlerts = apiConfigured ? apiAlerts : environmentAlerts;
  const nodeCounts = overview?.nodes ?? null;
  const statusCounts = {
    up: nodeCounts?.up ?? null,
    down: nodeCounts?.down ?? null,
    unknown: nodeCounts?.unknown ?? null,
  };
  const activeAlertCount = overview?.alerts?.firing ?? null;
  const apiMetricFields = {
    'CPU Usage': 'cpu_usage_percent',
    'Memory Usage': 'memory_usage_percent',
    'Disk Usage': 'disk_usage_percent',
  };
  const metrics = OVERVIEW_METRICS.map((item) => {
    if (item.title === 'Network I/O') {
      const values = environmentHosts
        .map((host) => host[item.field])
        .filter((value) => typeof value === 'number' && Number.isFinite(value));
      const value = values.length
        ? values.reduce((total, current) => total + current, 0) / values.length
        : null;
      return { item: { ...item, value }, signalLabel: 'DEMO' };
    }

    return {
      item: {
        ...item,
        value: status === 'success'
          ? overview?.avg_resource_usage?.[apiMetricFields[item.title]] ?? null
          : null,
        subtitle: status === 'success' && overview?.avg_resource_usage?.[apiMetricFields[item.title]] == null
          ? overview?.data_sources?.prometheus?.error ?? 'No metric sample returned by Backend'
          : 'Backend average across monitored nodes',
      },
      signalLabel: status === 'success'
        ? overview?.avg_resource_usage?.[apiMetricFields[item.title]] == null
          ? 'UNAVAILABLE'
          : 'BACKEND API'
        : status === 'error'
          ? 'UNAVAILABLE'
          : 'LOADING',
    };
  });
  const totalNodes = nodeCounts?.total ?? null;
  const summaryDetail = (group, fields) => {
    const values = overview?.[group];
    if (!values) return status === 'success' ? 'Not returned by Backend' : sourceLabel;
    return fields.map(([field, label]) => `${label} ${values[field] ?? '—'}`).join(' · ');
  };
  const statusPercent = (count) => (
    totalNodes && count !== null ? (count / totalNodes) * 100 : 0
  );
  const environmentLabel = environment === 'all' ? 'All environments' : ENVIRONMENT_LABELS[environment];
  const scrollTo = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const refreshDashboard = () => {
    setPulse((current) => current + 1);
    setLastRefresh(new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    reload();
    nodeInventoryState.reload();
    alertInventoryState.reload();
  };
  const sourceLabel = status === 'success'
    ? 'BACKEND API'
    : status === 'error'
      ? 'BACKEND API UNAVAILABLE'
      : 'CONNECTING BACKEND';

  return (
    <DashboardLayout
      activePage="overview"
      title="Tổng quan"
      alerts={apiConfigured ? [] : ALERTS}
      onRefresh={refreshDashboard}
      dataSource={status === 'success' ? 'api' : status}
    >
      <div className="iw-page">
        <div className="iw-banner">
          <Icon name="shield" size={17} />
          <span>
            <b>{sourceLabel}</b>
            {status === 'loading' && ' — Đang tải dữ liệu tổng quan.'}
            {status === 'error' && ` — ${error?.message ?? 'Không thể tải dữ liệu Backend.'}`}
            {status === 'success' && ` — Tổng hợp Backend${apiConfigured ? '; inventory lấy trực tiếp từ API.' : '; inventory chi tiết đang ở chế độ DEMO.'}`}
          </span>
          <span className="iw-banner-right">INFRAWATCH / M04</span>
        </div>
        {[...warnings, ...inventoryWarnings].length > 0 && (
          <div className="iw-banner" role="status">
            <Icon name="activity" size={17} />
            <span>
              <b>PARTIAL BACKEND DATA</b>
              {' — '}
              {[...warnings, ...inventoryWarnings].map((warning) => warning.message).join(' ')}
            </span>
          </div>
        )}
        <div className="iw-heading">
          <div>
            <div className="iw-eyebrow"><span /> INFRAWATCH INTELLIGENCE HUB <b>/</b> OVERVIEW</div>
            <h1>Tổng quan <span>hệ thống</span></h1>
            <p>Trạng thái nghiệp vụ của hạ tầng, dịch vụ và cảnh báo theo từng môi trường.</p>
          </div>
          <div className="iw-heading-date"><Icon name="clock" size={16} /><span>{apiConfigured ? 'BACKEND API' : 'DEMO'} · {new Date().toLocaleDateString('vi-VN', { day: '2-digit', month: 'long', year: 'numeric' })}</span></div>
        </div>
        <section className="iw-hero">
          <div className="iw-hero-copy">
            <span className="iw-hero-tag"><i /> OPERATIONS OVERVIEW · {environmentLabel.toUpperCase()} <Icon name="spark" size={15} /></span>
            <h2>Control every layer.<br /><span>See every signal.</span></h2>
            <p>Một không gian điều hành thống nhất, giúp theo dõi tài nguyên, độ sẵn sàng và những tín hiệu bất thường trong hệ thống.</p>
            <div className="iw-hero-buttons">
              <button className="iw-primary-btn" type="button" onClick={() => scrollTo('metrics')}>Khám phá tài nguyên <Icon name="arrow" size={17} /></button>
              <a className="iw-secondary-btn" href="#/hosts">Tình trạng máy chủ</a>
            </div>
            <span className="iw-hero-foot"><i /> BACKEND SUMMARY · {apiConfigured ? 'BACKEND INVENTORY' : 'DETAIL INVENTORY DEMO'}</span>
          </div>
          <OverviewSnapshot nodes={nodeCounts} status={status} />
        </section>
        <div className="iw-quick-status">
          <span><i className="mint" /> {statusCounts.up ?? '—'} nodes UP</span>
          <span><i className="rose" /> {statusCounts.down ?? '—'} nodes DOWN</span>
          <span><i className="amber" /> {activeAlertCount ?? '—'} alerts FIRING</span>
          <span className="iw-status-right">{sourceLabel} · {lastRefresh}</span>
        </div>
        <section className="iw-summary-grid" aria-label="Backend inventory summary">
          <SummaryStat
            label="Tổng nodes"
            value={nodeCounts?.total ?? '—'}
            detail={summaryDetail('nodes', [['up', 'UP'], ['down', 'DOWN']])}
            icon="server"
          />
          <SummaryStat
            label="Tổng containers"
            value={overview?.containers?.total ?? '—'}
            detail={summaryDetail('containers', [['running', 'Running'], ['exited', 'Exited']])}
            icon="box"
            tone="mint"
          />
          <SummaryStat
            label="Tổng services"
            value={overview?.services?.total ?? '—'}
            detail={summaryDetail('services', [['up', 'UP'], ['down', 'DOWN']])}
            icon="activity"
            tone="amber"
          />
          <SummaryStat
            label="Incidents đang mở"
            value={overview?.incidents?.open ?? '—'}
            detail={summaryDetail('incidents', [['detected', 'Detected'], ['acknowledged', 'Acknowledged']])}
            icon="bell"
            tone="rose"
          />
        </section>
        <section id="metrics" className="iw-metrics-grid" aria-label="Tổng quan tài nguyên">
          {metrics.map(({ item, signalLabel }) => (
            <MetricCard
              key={item.title}
              item={item}
              pulse={signalLabel === 'DEMO' ? pulse : 0}
              signalLabel={signalLabel}
            />
          ))}
        </section>
        <section className="iw-analytics-grid">
          <article className="iw-panel iw-distribution-panel">
            <div className="iw-panel-head">
              <div><div className="iw-section-eyebrow">OPERATIONAL STATUS / BACKEND API</div><h3>Tình trạng nodes</h3><p>{environmentLabel} · summary endpoint, không phải chuỗi metrics.</p></div>
              <span className="iw-panel-kebab" aria-label="Trạng thái API"><Icon name="shield" size={18} /></span>
            </div>
            <div className="iw-donut-layout">
              <div
                className="iw-donut"
                role="img"
                aria-label={nodeCounts
                  ? `${statusCounts.up} nodes UP, ${statusCounts.down} nodes DOWN, ${statusCounts.unknown} UNKNOWN`
                  : `Backend node counts ${status}`}
                style={{ background: `conic-gradient(#5bdec6 0 ${statusPercent(statusCounts.up)}%, #ff7e9b ${statusPercent(statusCounts.up)}% ${statusPercent(statusCounts.up + statusCounts.down)}%, #ffbd7c ${statusPercent(statusCounts.up + statusCounts.down)}% 100%)` }}
              >
                <div className="iw-donut-center"><strong>{totalNodes ?? '—'}</strong><span>TOTAL NODES</span></div>
              </div>
              <div className="iw-donut-labels">
                <div><span><i className="mint" />UP</span><b>{statusCounts.up ?? '—'} <small>{statusCounts.up === null ? '—' : `${Math.round(statusPercent(statusCounts.up))}%`}</small></b></div>
                <div><span><i className="rose" />DOWN</span><b>{statusCounts.down ?? '—'} <small>{statusCounts.down === null ? '—' : `${Math.round(statusPercent(statusCounts.down))}%`}</small></b></div>
                <div><span><i className="amber" />UNKNOWN</span><b>{statusCounts.unknown ?? '—'} <small>{statusCounts.unknown === null ? '—' : `${Math.round(statusPercent(statusCounts.unknown))}%`}</small></b></div>
              </div>
            </div>
            <div className="iw-distribution-foot"><Icon name="shield" size={17} /><span>{nodeCounts ? 'Node counts được tổng hợp từ Backend API.' : 'Backend node counts chưa khả dụng; không thay bằng DEMO.'}</span></div>
          </article>
          <article className="iw-panel iw-dashboard-boundary">
            <div className="iw-panel-head">
              <div><div className="iw-section-eyebrow">PRODUCT BOUNDARY</div><h3>Đúng công cụ cho đúng việc</h3><p>React tập trung luồng vận hành; không thay thế phân tích kỹ thuật chuyên sâu.</p></div>
            </div>
            <div className="iw-boundary-list">
              <div className="iw-boundary-item">
                <span className="iw-boundary-icon iw-boundary-icon--react"><Icon name="dashboard" size={20} /></span>
                <div><strong>InfraWatch React</strong><span>Environment scope, inventory, trạng thái dịch vụ và ngữ cảnh alert/incident.</span></div>
                <b>OPERATIONS</b>
              </div>
              <div className="iw-boundary-item">
                <span className="iw-boundary-icon iw-boundary-icon--grafana"><Icon name="activity" size={20} /></span>
                <div><strong>Grafana</strong><span>Biểu đồ time-series chuyên sâu, khám phá metrics và drill-down kỹ thuật.</span></div>
                <b>ANALYSIS</b>
              </div>
            </div>
            <div className="iw-distribution-foot"><Icon name="shield" size={17} /><span>Grafana link chưa được cấu hình trong prototype này.</span></div>
          </article>
        </section>
        <section className="iw-bottom-grid">
          <article className="iw-panel iw-hosts-panel" id="hosts">
            <div className="iw-panel-head iw-panel-head--wrap">
              <div><div className="iw-section-eyebrow">HOST INVENTORY / {apiConfigured ? 'BACKEND API' : 'DEMO'}</div><h3>Máy chủ đang giám sát</h3><p>{apiConfigured ? 'Node inventory lấy từ Backend API-004.' : 'Fixture trình bày; API tổng quan không trả danh sách host chi tiết.'}</p></div>
              <div className="iw-table-tools">
                <label className="iw-search">
                  <Icon name="search" size={16} />
                  <input aria-label="Tìm máy chủ" placeholder="Tìm kiếm máy chủ..." value={search} onChange={(event) => setSearch(event.target.value)} />
                </label>
                {!apiConfigured && <button className="iw-outline-btn" type="button" onClick={() => exportDemoCsv(filteredHosts)} title="Xuất danh sách host đang hiển thị"><Icon name="download" size={16} /><span>CSV</span></button>}
              </div>
            </div>
            <div className="iw-table-scroll">
              <table>
                <thead><tr><th scope="col">MÁY CHỦ</th><th scope="col">CPU</th><th scope="col">MEMORY</th><th scope="col">TRẠNG THÁI</th></tr></thead>
                <tbody>
                  {visibleHosts.map((host) => (
                    <tr key={host.node_id ?? host.id}>
                      <td>
                        <a className="iw-host-name iw-host-link" href="#/hosts">
                          <span className="iw-host-symbol"><Icon name="server" size={18} /></span>
                          <span><strong>{host.id}</strong><small>{host.node_id} · {host.ip ?? '—'}</small></span>
                        </a>
                      </td>
                      <td><span className="iw-cell-meter"><span>{host.cpu == null ? '—' : `${host.cpu}%`}</span><span className="iw-mini-bar"><i style={{ width: `${host.cpu ?? 0}%` }} /></span></span></td>
                      <td><span className="iw-cell-meter"><span>{host.memory == null ? '—' : `${host.memory}%`}</span><span className="iw-mini-bar"><i style={{ width: `${host.memory ?? 0}%` }} /></span></span></td>
                      <td><StatusBadge state={host.state} /></td>
                    </tr>
                  ))}
                  {visibleHosts.length === 0 && <tr><td colSpan="4" className="iw-empty">{apiConfigured ? nodeInventoryState.status === 'error' ? nodeInventoryState.error?.message : nodeInventoryState.status === 'loading' ? 'Đang tải node inventory...' : 'Không có node trong phạm vi đã chọn.' : 'Không tìm thấy máy chủ phù hợp trong dữ liệu mẫu.'}</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="iw-table-footer"><span>{apiConfigured ? `Hiển thị ${visibleHosts.length}/${nodeInventoryState.data?.pagination.total_items ?? '—'} máy chủ` : `Hiển thị ${visibleHosts.length}/${environmentHosts.length} máy chủ` } · {environmentLabel}</span><span>{apiConfigured ? 'BACKEND API' : 'Sample IPs · RFC 5737'}</span></div>
          </article>
          <article className="iw-panel iw-alerts-panel">
            <div className="iw-panel-head">
              <div><div className="iw-section-eyebrow">OPERATIONS FEED / {apiConfigured ? 'BACKEND API' : 'DEMO'}</div><h3>Hoạt động gần đây</h3><p>{apiConfigured ? 'Cảnh báo hiện hành từ API-021.' : 'Cảnh báo và sự kiện mô phỏng'}</p></div>
              <span className="iw-alert-count">{apiConfigured ? alertInventoryState.data?.pagination.total_items ?? '—' : visibleAlerts.length}</span>
            </div>
            <div className="iw-timeline">
              {visibleAlerts.map((alert) => (
                <div className="iw-timeline-item" key={alert.id ?? `${alert.host}-${alert.title}`}>
                  <span className={`iw-alert-icon iw-alert-icon--${alert.severity.toLowerCase()}`}><Icon name={alert.icon ?? 'bell'} size={18} /></span>
                  <div className="iw-alert-details"><strong>{alert.title}</strong><span>{alert.host} <b>·</b> {alert.when}</span></div>
                  <span className={`iw-alert-severity iw-alert-severity--${alert.severity.toLowerCase()}`}>{alert.severity}</span>
                </div>
              ))}
              {visibleAlerts.length === 0 && <p className="iw-empty">{apiConfigured ? alertInventoryState.status === 'error' ? alertInventoryState.error?.message : alertInventoryState.status === 'loading' ? 'Đang tải alert inventory...' : 'Không có alert trong môi trường này.' : 'Không có alert trong môi trường này.'}</p>}
            </div>
            <div className="iw-operations-note"><Icon name="spark" size={16} /><p><strong>Operational boundary</strong> React trình bày inventory và trạng thái vận hành; Grafana dành cho phân tích metrics chuyên sâu. {apiConfigured ? 'Alert list chỉ gồm trạng thái hiện hành từ Backend.' : 'Dữ liệu màn hình hiện là mock.'}</p></div>
          </article>
        </section>
        <footer className="iw-footer"><span>© 2026 InfraWatch · Infrastructure Monitoring Platform</span><span>Built by <strong>M04 / Phan Tấn Thuận</strong> · {apiConfigured ? 'Backend API integration' : 'Demo data'}</span></footer>
      </div>
    </DashboardLayout>
  );
}
