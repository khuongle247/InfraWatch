import React, { useState } from 'react';
import DashboardLayout from '../layouts/DashboardLayout.jsx';
import Icon from '../components/common/Icon.jsx';
import MetricCard from '../components/common/MetricCard.jsx';
import StatusBadge from '../components/common/StatusBadge.jsx';
import { ALERTS, HOSTS, OVERVIEW_METRICS } from '../data/monitoringDemo.js';
import { useEnvironmentFilter } from '../contexts/EnvironmentFilterContext.jsx';
import { ENVIRONMENT_LABELS, filterByEnvironment } from '../utils/environments.js';
import { serializeDemoHostsCsv } from '../utils/demoHostsCsv.js';

function OverviewSnapshot({ hosts }) {
  const statuses = [
    { label: 'UP', className: 'mint' },
    { label: 'DOWN', className: 'rose' },
    { label: 'UNKNOWN', className: 'amber' },
  ].map((status) => ({
    ...status,
    count: hosts.filter((host) => host.state === status.label).length,
  }));
  const total = hosts.length;

  return (
    <div className="iw-snapshot-console" aria-label={`Tóm tắt trạng thái môi trường demo, ${total} hosts`}>
      <div className="iw-snapshot-head">
        <span className="iw-snapshot-label"><Icon name="activity" size={15} /> INFRASTRUCTURE SNAPSHOT</span>
        <span className="iw-snapshot-tag">DEMO</span>
      </div>
      <div className="iw-snapshot-total"><strong>{String(total).padStart(2, '0')}</strong><span><b>hosts</b><small>trong môi trường mô phỏng</small></span></div>
      <div className="iw-snapshot-bar" aria-hidden="true">
        {statuses.map((status) => (
          <i className={status.className} key={status.label} style={{ width: `${total ? (status.count / total) * 100 : 0}%` }} />
        ))}
      </div>
      <div className="iw-snapshot-legend">
        {statuses.map((status) => (
          <div key={status.label}><span><i className={status.className} /> {status.label}</span><b>{String(status.count).padStart(2, '0')}</b></div>
        ))}
      </div>
      <div className="iw-snapshot-sources">
        <span>DATA SOURCES</span>
        <strong><i /> Live integrations are not connected</strong>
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
  const environmentHosts = filterByEnvironment(HOSTS, environment);
  const environmentAlerts = filterByEnvironment(ALERTS, environment);
  const query = search.trim().toLowerCase();
  const filteredHosts = environmentHosts.filter((host) => (
    `${host.id} ${host.node_id} ${host.ip} ${host.role} ${host.site} ${host.state}`.toLowerCase().includes(query)
  ));
  const statusCounts = {
    up: environmentHosts.filter((host) => host.state === 'UP').length,
    down: environmentHosts.filter((host) => host.state === 'DOWN').length,
    unknown: environmentHosts.filter((host) => host.state === 'UNKNOWN').length,
  };
  const activeAlertCount = environmentAlerts.filter((alert) => alert.state === 'FIRING').length;
  const metrics = OVERVIEW_METRICS.map((item) => {
    const values = environmentHosts
      .map((host) => host[item.field])
      .filter((value) => typeof value === 'number' && Number.isFinite(value));
    const value = values.length ? values.reduce((total, current) => total + current, 0) / values.length : null;
    return { ...item, value };
  });
  const totalHosts = environmentHosts.length;
  const statusPercent = (count) => (totalHosts ? (count / totalHosts) * 100 : 0);
  const environmentLabel = environment === 'all' ? 'All environments' : ENVIRONMENT_LABELS[environment];
  const scrollTo = (id) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const refreshDemo = () => {
    setPulse((current) => current + 1);
    setLastRefresh(new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
  };

  return (
    <DashboardLayout activePage="overview" title="Tổng quan" alerts={ALERTS} onRefresh={refreshDemo}>
      <div className="iw-page">
        <div className="iw-banner">
          <Icon name="shield" size={17} />
          <span><b>PREVIEW BUILD</b> — Giao diện dùng số liệu minh họa; chưa kết nối Prometheus/FastAPI.</span>
          <span className="iw-banner-right">INFRAWATCH / M04</span>
        </div>
        <div className="iw-heading">
          <div>
            <div className="iw-eyebrow"><span /> INFRAWATCH INTELLIGENCE HUB <b>/</b> OVERVIEW</div>
            <h1>Tổng quan <span>hệ thống</span></h1>
            <p>Trạng thái nghiệp vụ của hạ tầng, dịch vụ và cảnh báo theo từng môi trường.</p>
          </div>
          <div className="iw-heading-date"><Icon name="clock" size={16} /><span>DEMO · {new Date().toLocaleDateString('vi-VN', { day: '2-digit', month: 'long', year: 'numeric' })}</span></div>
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
            <span className="iw-hero-foot"><i /> DEMO ENVIRONMENT / SIMULATION DATA</span>
          </div>
          <OverviewSnapshot hosts={environmentHosts} />
        </section>
        <div className="iw-quick-status">
          <span><i className="mint" /> {statusCounts.up} nodes UP</span>
          <span><i className="rose" /> {statusCounts.down} nodes DOWN</span>
          <span><i className="amber" /> {activeAlertCount} alerts FIRING</span>
          <span className="iw-status-right">SIMULATION DATA · {lastRefresh}</span>
        </div>
        <section id="metrics" className="iw-metrics-grid" aria-label="Tổng quan tài nguyên">
          {metrics.map((item) => <MetricCard key={item.title} item={item} pulse={pulse} />)}
        </section>
        <section className="iw-analytics-grid">
          <article className="iw-panel iw-distribution-panel">
            <div className="iw-panel-head">
              <div><div className="iw-section-eyebrow">OPERATIONAL STATUS / DEMO</div><h3>Tình trạng nodes</h3><p>{environmentLabel} · tổng hợp trạng thái, không phải chuỗi metrics.</p></div>
              <span className="iw-panel-kebab" aria-label="Trạng thái mẫu"><Icon name="shield" size={18} /></span>
            </div>
            <div className="iw-donut-layout">
              <div
                className="iw-donut"
                role="img"
                aria-label={`${statusCounts.up} nodes UP, ${statusCounts.down} nodes DOWN, ${statusCounts.unknown} UNKNOWN`}
                style={{ background: `conic-gradient(#5bdec6 0 ${statusPercent(statusCounts.up)}%, #ff7e9b ${statusPercent(statusCounts.up)}% ${statusPercent(statusCounts.up + statusCounts.down)}%, #ffbd7c ${statusPercent(statusCounts.up + statusCounts.down)}% 100%)` }}
              >
                <div className="iw-donut-center"><strong>{totalHosts}</strong><span>TOTAL NODES</span></div>
              </div>
              <div className="iw-donut-labels">
                <div><span><i className="mint" />UP</span><b>{statusCounts.up} <small>{Math.round(statusPercent(statusCounts.up))}%</small></b></div>
                <div><span><i className="rose" />DOWN</span><b>{statusCounts.down} <small>{Math.round(statusPercent(statusCounts.down))}%</small></b></div>
                <div><span><i className="amber" />UNKNOWN</span><b>{statusCounts.unknown} <small>{Math.round(statusPercent(statusCounts.unknown))}%</small></b></div>
              </div>
            </div>
            <div className="iw-distribution-foot"><Icon name="shield" size={17} /><span>DEMO · Chưa xác minh với API hoặc Prometheus.</span></div>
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
              <div><div className="iw-section-eyebrow">HOST INVENTORY / DEMO</div><h3>Máy chủ đang giám sát</h3><p>Chọn một host để mở trang Host Monitoring.</p></div>
              <div className="iw-table-tools">
                <label className="iw-search">
                  <Icon name="search" size={16} />
                  <input aria-label="Tìm máy chủ" placeholder="Tìm kiếm máy chủ..." value={search} onChange={(event) => setSearch(event.target.value)} />
                </label>
                <button className="iw-outline-btn" type="button" onClick={() => exportDemoCsv(filteredHosts)} title="Xuất danh sách host đang hiển thị"><Icon name="download" size={16} /><span>CSV</span></button>
              </div>
            </div>
            <div className="iw-table-scroll">
              <table>
                <thead><tr><th scope="col">MÁY CHỦ</th><th scope="col">CPU</th><th scope="col">MEMORY</th><th scope="col">TRẠNG THÁI</th></tr></thead>
                <tbody>
                  {filteredHosts.map((host) => (
                    <tr key={host.id}>
                      <td>
                        <a className="iw-host-name iw-host-link" href="#/hosts">
                          <span className="iw-host-symbol"><Icon name="server" size={18} /></span>
                          <span><strong>{host.id}</strong><small>{host.node_id} · {host.ip}</small></span>
                        </a>
                      </td>
                      <td><span className="iw-cell-meter"><span>{host.cpu === null ? '—' : `${host.cpu}%`}</span><span className="iw-mini-bar"><i style={{ width: `${host.cpu ?? 0}%` }} /></span></span></td>
                      <td><span className="iw-cell-meter"><span>{host.memory === null ? '—' : `${host.memory}%`}</span><span className="iw-mini-bar"><i style={{ width: `${host.memory ?? 0}%` }} /></span></span></td>
                      <td><StatusBadge state={host.state} /></td>
                    </tr>
                  ))}
                  {filteredHosts.length === 0 && <tr><td colSpan="4" className="iw-empty">Không tìm thấy máy chủ phù hợp trong dữ liệu mẫu.</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="iw-table-footer"><span>Hiển thị {filteredHosts.length}/{environmentHosts.length} máy chủ · {environmentLabel}</span><span>Sample IPs · RFC 5737</span></div>
          </article>
          <article className="iw-panel iw-alerts-panel">
            <div className="iw-panel-head">
              <div><div className="iw-section-eyebrow">OPERATIONS FEED</div><h3>Hoạt động gần đây</h3><p>Cảnh báo và sự kiện mô phỏng</p></div>
              <span className="iw-alert-count">{environmentAlerts.length}</span>
            </div>
            <div className="iw-timeline">
              {environmentAlerts.map((alert) => (
                <div className="iw-timeline-item" key={`${alert.host}-${alert.title}`}>
                  <span className={`iw-alert-icon iw-alert-icon--${alert.severity.toLowerCase()}`}><Icon name={alert.icon} size={18} /></span>
                  <div className="iw-alert-details"><strong>{alert.title}</strong><span>{alert.host} <b>·</b> {alert.when}</span></div>
                  <span className={`iw-alert-severity iw-alert-severity--${alert.severity.toLowerCase()}`}>{alert.severity}</span>
                </div>
              ))}
              {environmentAlerts.length === 0 && <p className="iw-empty">Không có alert trong môi trường này.</p>}
            </div>
            <div className="iw-operations-note"><Icon name="spark" size={16} /><p><strong>Prototype navigation</strong> Bộ lọc môi trường áp dụng cho Overview, Hosts, Containers, Services, Alerts và notification menu. Dữ liệu vẫn là mock.</p></div>
          </article>
        </section>
        <footer className="iw-footer"><span>© 2026 InfraWatch · Infrastructure Monitoring Platform</span><span>Built by <strong>M04 / Phan Tấn Thuận</strong> · W05 IF-004 · Demo data</span></footer>
      </div>
    </DashboardLayout>
  );
}
