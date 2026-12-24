import React, { useEffect, useState } from 'react';
import DashboardLayout from '../../layouts/DashboardLayout.jsx';
import { ErrorState } from '../common/ErrorState.jsx';
import Icon from '../common/Icon.jsx';
import { LoadingState } from '../common/LoadingState.jsx';
import PageHeading from '../common/PageHeading.jsx';
import StatusBadge from '../common/StatusBadge.jsx';
import useMonitoringInventory from '../../hooks/useMonitoringInventory.js';
import { getMonitoringResourceConfig, loadMonitoringResourceDetail } from '../../services/monitoringInventoryService.js';

const PAGE_SIZE = 20;

const RESOURCE_LABELS = {
  nodes: { title: 'Máy chủ', heading: 'Hosts / Nodes', description: 'Inventory node và trạng thái từ Backend.' },
  containers: { title: 'Containers', heading: 'Containers / Instances', description: 'Inventory containers và runtime state từ Backend.' },
  services: { title: 'Dịch vụ', heading: 'Services', description: 'Danh mục dịch vụ và trạng thái khả dụng từ Backend.' },
  alerts: { title: 'Cảnh báo', heading: 'Alerts', description: 'Cảnh báo đang hoạt động từ Alertmanager qua Backend.' },
};

function fieldsFor(resource, record) {
  if (resource === 'nodes') return [
    ['Node', record.hostname ?? record.nodeId],
    ['Node ID', record.nodeId],
    ['IP address', record.ipAddress],
    ['Provider / Region', [record.provider, record.region].filter(Boolean).join(' · ')],
    ['DC / Rack', [record.dc, record.rack].filter(Boolean).join(' · ')],
    ['CPU', record.latestMetrics?.cpu_usage_percent == null ? null : `${record.latestMetrics.cpu_usage_percent}%`],
    ['Memory', record.latestMetrics?.memory_usage_percent == null ? null : `${record.latestMetrics.memory_usage_percent}%`],
  ];
  if (resource === 'containers') return [
    ['Name', record.name],
    ['Image', record.image],
    ['Runtime ID', record.runtimeId],
    ['Node UUID', record.nodeId],
    ['Node', record.node?.hostname ?? record.node?.nodeId],
    ['CPU', record.latestMetrics?.cpu_usage_percent == null ? null : `${record.latestMetrics.cpu_usage_percent}%`],
    ['Memory', record.latestMetrics?.memory_usage_bytes == null ? null : `${record.latestMetrics.memory_usage_bytes} bytes`],
  ];
  if (resource === 'services') return [
    ['Name', record.name],
    ['Protocol', record.protocol],
    ['Endpoint', record.endpointUrl],
    ['Description', record.description],
    ['Open alerts', record.openAlertCount],
  ];
  return [
    ['Alert', record.name],
    ['Instance', record.source],
    ['Severity', record.severity],
    ['State', record.state],
    ['Summary', record.summary],
    ['Starts at', record.startsAt],
    ['Fingerprint', record.fingerprint],
  ];
}

function recordId(resource, record) {
  return resource === 'alerts' ? record.fingerprint : record.id;
}

export default function ApiInventoryView({ resource, environment, onRefresh }) {
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState({ status: 'idle', record: null, error: null });
  const config = getMonitoringResourceConfig(resource);
  const labels = RESOURCE_LABELS[resource];
  const state = useMonitoringInventory(resource, {
    environment,
    query,
    status,
    severity,
    page,
    pageSize: PAGE_SIZE,
  });
  const records = state.data?.records ?? [];
  const dataSource = state.status === 'success'
    ? 'api'
    : state.status === 'error'
      ? 'error'
      : 'loading';
  const selected = records.find((item) => recordId(resource, item) === selectedId) ?? records[0] ?? null;
  const selectedKey = selected ? recordId(resource, selected) : null;

  useEffect(() => {
    setPage(1);
    setSelectedId(null);
  }, [environment, query, status, severity]);

  useEffect(() => {
    if (!selectedKey) {
      setDetail({ status: 'idle', record: null, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setDetail({ status: 'loading', record: null, error: null });
    loadMonitoringResourceDetail({ resource, id: selectedKey, signal: controller.signal })
      .then(({ record, warnings }) => setDetail({ status: 'success', record, warnings, error: null }))
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        setDetail({ status: 'error', record: null, error });
      });
    return () => controller.abort();
  }, [resource, selectedKey]);

  const refresh = () => {
    state.reload();
    onRefresh?.();
  };

  return (
    <DashboardLayout activePage={resource === 'nodes' ? 'hosts' : resource} title={labels.title} onRefresh={refresh} dataSource={dataSource}>
      <div className="iw-page iw-monitor-page">
        <div className="iw-banner">
          <Icon name="shield" size={17} />
          <span><b>BACKEND API</b> — Dữ liệu inventory lấy từ API; không thay thế bằng dữ liệu demo khi có lỗi.</span>
          <span className="iw-banner-right">INFRAWATCH / M04</span>
        </div>
        <PageHeading
          eyebrow={`INFRAWATCH / OPERATIONS / ${resource.toUpperCase()}`}
          title={labels.heading}
          description={labels.description}
          action={<button className="iw-outline-btn" type="button" onClick={refresh}><Icon name="activity" size={16} /> Làm mới</button>}
        />
        {state.status === 'loading' && <LoadingState label="Đang tải dữ liệu từ Backend..." />}
        {state.status === 'error' && (
          <ErrorState
            title="Không thể tải dữ liệu"
            message={state.error?.message ?? 'Backend API request failed.'}
            onRetry={refresh}
          />
        )}
        {state.status === 'success' && (
          <>
            {state.data.warnings.length > 0 && (
              <div className="iw-banner" role="status">
                <Icon name="activity" size={17} />
                <span><b>PARTIAL DATA</b> — {state.data.warnings.map((warning) => warning.message).join(' ')}</span>
              </div>
            )}
            <section className="iw-panel iw-api-inventory">
              <div className="iw-panel-head iw-panel-head--wrap">
                <div><div className="iw-section-eyebrow">BACKEND INVENTORY</div><h3>{labels.heading}</h3><p>{state.data.pagination.total_items} bản ghi · trang {state.data.pagination.page}/{state.data.pagination.total_pages}</p></div>
                <div className="iw-monitor-tools">
                  <label className="iw-search">
                    <Icon name="search" size={16} />
                    <input aria-label={`Tìm ${labels.heading}`} placeholder={`Tìm theo ${config.searchLabel}...`} value={query} onChange={(event) => setQuery(event.target.value)} />
                  </label>
                  <label className="iw-filter-select">
                    <span className="visually-hidden">Lọc theo trạng thái</span>
                    <select aria-label="Lọc theo trạng thái" value={status} onChange={(event) => setStatus(event.target.value)}>
                      <option value="all">Tất cả trạng thái</option>
                      {config.statuses.map((value) => <option value={value} key={value}>{value}</option>)}
                    </select>
                  </label>
                  {resource === 'alerts' && (
                    <label className="iw-filter-select">
                      <span className="visually-hidden">Lọc theo mức độ</span>
                      <select aria-label="Lọc theo mức độ cảnh báo" value={severity} onChange={(event) => setSeverity(event.target.value)}>
                        <option value="all">Tất cả mức độ</option>
                        {['CRITICAL', 'WARNING', 'INFO'].map((value) => <option value={value} key={value}>{value}</option>)}
                      </select>
                    </label>
                  )}
                </div>
              </div>
              <div className="iw-entity-list">
                {records.map((record, index) => {
                  const key = recordId(resource, record);
                  const name = record.name ?? record.hostname ?? record.nodeId ?? key ?? 'Unnamed record';
                  const secondary = record.nodeId
                    ?? record.source
                    ?? record.endpointUrl
                    ?? record.image
                    ?? record.id
                    ?? 'Metadata not supplied';
                  return (
                    <button
                      type="button"
                      className={`iw-entity-row ${key === selectedKey ? 'is-selected' : ''}`}
                      key={key ?? `${resource}-${index}`}
                      onClick={() => setSelectedId(key)}
                      aria-pressed={key === selectedKey}
                    >
                      <span className="iw-entity-row-icon"><Icon name={resource === 'alerts' ? 'bell' : resource === 'services' ? 'activity' : resource === 'containers' ? 'box' : 'server'} size={18} /></span>
                      <span className="iw-entity-row-main"><strong>{name}</strong><small>{secondary}</small></span>
                      <StatusBadge state={record.severity ?? record.status ?? record.state ?? 'UNKNOWN'} />
                      <span className="iw-entity-row-chevron"><Icon name="chevron" size={16} /></span>
                    </button>
                  );
                })}
                {records.length === 0 && <div className="iw-monitor-empty iw-monitor-empty--inline" role="status"><Icon name="search" /><strong>Không có bản ghi phù hợp</strong><span>Thử đổi từ khóa hoặc trạng thái.</span></div>}
              </div>
              <div className="iw-table-footer">
                <span>Hiển thị {records.length} / {state.data.pagination.total_items} bản ghi</span>
                <span className="iw-api-pagination">
                  <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Trước</button>
                  <button type="button" disabled={page >= state.data.pagination.total_pages} onClick={() => setPage((value) => value + 1)}>Sau</button>
                </span>
              </div>
            </section>
            {selected && (
              <section className="iw-panel iw-api-detail" aria-live="polite">
                <div className="iw-panel-head"><div><div className="iw-section-eyebrow">RESOURCE DETAILS / API</div><h3>Chi tiết bản ghi</h3></div>{detail.status === 'loading' && <span>Đang tải...</span>}</div>
                {detail.status === 'error' && <p role="alert">{detail.error?.message ?? 'Không thể tải chi tiết.'}</p>}
                <dl className="iw-monitor-meta">
                  {fieldsFor(resource, detail.record ?? selected).map(([label, value]) => (
                    <div key={label}><dt>{label}</dt><dd>{value == null || value === '' ? '—' : String(value)}</dd></div>
                  ))}
                </dl>
                {detail.status === 'success' && detail.warnings?.length > 0 && (
                  <p role="status">{detail.warnings.map((warning) => warning.message).join(' ')}</p>
                )}
              </section>
            )}
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
