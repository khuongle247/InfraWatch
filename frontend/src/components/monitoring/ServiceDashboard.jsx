import React, { useEffect, useState } from 'react';
import DashboardLayout from '../../layouts/DashboardLayout.jsx';
import { useEnvironmentFilter } from '../../contexts/EnvironmentFilterContext.jsx';
import { ErrorState } from '../common/ErrorState.jsx';
import Icon from '../common/Icon.jsx';
import { LoadingState } from '../common/LoadingState.jsx';
import PageHeading from '../common/PageHeading.jsx';
import StatusBadge from '../common/StatusBadge.jsx';
import SummaryStat from '../common/SummaryStat.jsx';
import useMonitoringInventory from '../../hooks/useMonitoringInventory.js';
import useMonitoringOverview from '../../hooks/useMonitoringOverview.js';
import {
  getMonitoringResourceConfig,
  loadMonitoringResourceDetail,
} from '../../services/monitoringInventoryService.js';

const PAGE_SIZE = 20;

const SUMMARY_CARDS = [
  { label: 'Tổng dịch vụ', key: 'total', icon: 'activity', tone: 'blue' },
  { label: 'UP', key: 'up', icon: 'check', tone: 'mint' },
  { label: 'DOWN', key: 'down', icon: 'close', tone: 'rose' },
  { label: 'DEGRADED', key: 'degraded', icon: 'bell', tone: 'amber' },
  { label: 'UNKNOWN', key: 'unknown', icon: 'activity', tone: 'blue' },
];

function displayValue(value, fallback = '—') {
  return value == null || value === '' ? fallback : String(value);
}

function uniqueWarnings(warnings) {
  const distinct = new Map();
  for (const warning of warnings) {
    distinct.set(`${warning.code}:${warning.message}`, warning);
  }
  return [...distinct.values()];
}

function serviceStatusNote(status) {
  if (status === 'UNKNOWN') return 'Trạng thái dịch vụ chưa được xác minh; Backend chưa có dữ liệu probe gần đây.';
  if (status === 'UNAVAILABLE') return 'Dữ liệu trạng thái dịch vụ hiện không khả dụng.';
  return null;
}

function RelatedRecords({ title, records, kind }) {
  return (
    <section className="iw-service-related" aria-label={title}>
      <div className="iw-service-related-head">
        <h4>{title}</h4>
        <span>{records == null ? '—' : records.length}</span>
      </div>
      {records == null ? (
        <p className="iw-service-related-empty" role="status">Backend chưa cung cấp dữ liệu liên kết.</p>
      ) : records.length === 0 ? (
        <p className="iw-service-related-empty">Không có liên kết được khai báo.</p>
      ) : (
        <ul className="iw-service-related-list">
          {records.map((record, index) => {
            const label = kind === 'nodes'
              ? record.hostname ?? record.nodeId ?? record.id
              : kind === 'containers'
                ? record.name ?? record.id
                : record.name ?? record.id;
            const detail = kind === 'alerts'
              ? [record.state, record.summary ?? record.source].filter(Boolean).join(' · ')
              : kind === 'containers'
                ? record.image
                : record.nodeId;
            const key = record.id ?? record.fingerprint ?? `${kind}-${index}`;
            return (
              <li key={key}>
                <span className="iw-service-related-copy">
                  <strong>{displayValue(label, 'Bản ghi không có tên')}</strong>
                  {detail && <small>{detail}</small>}
                </span>
                <StatusBadge state={kind === 'alerts' ? record.severity ?? 'UNKNOWN' : record.status ?? 'UNKNOWN'} />
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function ServiceDetails({ service, detailState }) {
  if (!service) {
    return (
      <section className="iw-panel iw-service-detail iw-monitor-empty" role="status">
        <Icon name="activity" size={26} />
        <strong>Chưa chọn dịch vụ</strong>
        <span>Chọn một dịch vụ trong danh sách để xem chi tiết.</span>
      </section>
    );
  }

  const unavailableNote = serviceStatusNote(service.status);
  const detail = [
    ['Environment ID', service.environmentId],
    ['Protocol', service.protocol],
    ['Endpoint', service.endpointUrl],
    ['Đang giám sát', service.isMonitored === null ? null : service.isMonitored ? 'Có' : 'Không'],
    ['Alert đang mở', service.openAlertCount],
    ['Mô tả', service.description],
    ['Tạo lúc', service.createdAt],
    ['Cập nhật lúc', service.updatedAt],
  ];

  return (
    <section className="iw-panel iw-service-detail" aria-labelledby="iw-service-detail-title">
      <div className="iw-panel-head">
        <div>
          <div className="iw-section-eyebrow">SERVICE PROFILE / BACKEND</div>
          <h3 id="iw-service-detail-title">Chi tiết dịch vụ</h3>
          <p>Thông tin lấy từ bản ghi Service và các liên kết Backend.</p>
        </div>
        <StatusBadge state={service.status ?? 'UNKNOWN'} />
      </div>
      {detailState.status === 'loading' && <p className="iw-service-detail-state" role="status">Đang tải chi tiết dịch vụ…</p>}
      {detailState.status === 'error' && (
        <p className="iw-service-detail-error" role="alert">
          Không thể tải chi tiết: {detailState.error?.message ?? 'Backend API request failed.'}
        </p>
      )}
      {unavailableNote && (
        <div className="iw-service-unavailable" role="status">
          <Icon name="activity" size={16} />
          <span>{unavailableNote}</span>
        </div>
      )}
      <div className="iw-service-profile">
        <span className="iw-monitor-entity-icon iw-monitor-entity-icon--service"><Icon name="activity" size={20} /></span>
        <div>
          <strong>{displayValue(service.name, 'Unnamed service')}</strong>
          <span>{displayValue(service.endpointUrl, 'Endpoint chưa được cung cấp')}</span>
        </div>
      </div>
      <dl className="iw-monitor-meta iw-service-meta">
        {detail.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{displayValue(value, label === 'Alert đang mở' ? 'Không khả dụng' : '—')}</dd>
          </div>
        ))}
      </dl>
      <div className="iw-service-related-grid">
        <RelatedRecords title="Nodes liên kết" records={service.nodes} kind="nodes" />
        <RelatedRecords title="Containers liên kết" records={service.containers} kind="containers" />
        <RelatedRecords title="Alerts liên quan" records={service.alerts} kind="alerts" />
      </div>
      <p className="iw-service-metrics-note">
        <Icon name="shield" size={15} />
        API Service hiện không trả latency/response-time metrics; không hiển thị số liệu mô phỏng.
      </p>
    </section>
  );
}

export default function ServiceDashboard() {
  const { environment } = useEnvironmentFilter();
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [protocol, setProtocol] = useState('all');
  const [sort, setSort] = useState('name');
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState(null);
  const [detailRevision, setDetailRevision] = useState(0);
  const [detailState, setDetailState] = useState({ status: 'idle', record: null, error: null });
  const config = getMonitoringResourceConfig('services');
  const inventory = useMonitoringInventory('services', {
    environment,
    query,
    status,
    protocol,
    sort,
    page,
    pageSize: PAGE_SIZE,
  });
  const overview = useMonitoringOverview(environment);
  const records = inventory.data?.records ?? [];
  const selected = records.find((service) => service.id === selectedId) ?? records[0] ?? null;
  const selectedKey = selected?.id ?? null;
  const selectedService = detailState.record ?? selected;
  const summary = overview.data?.services;
  const warnings = uniqueWarnings([
    ...(overview.warnings ?? []),
    ...(inventory.data?.warnings ?? []),
    ...(detailState.status === 'success' ? detailState.warnings ?? [] : []),
  ]);
  const dataSource = inventory.status === 'success'
    ? 'api'
    : inventory.status === 'error' || inventory.status === 'disabled'
      ? 'error'
      : 'loading';
  const totalPages = inventory.data?.pagination.total_pages ?? 0;

  useEffect(() => {
    setPage(1);
    setSelectedId(null);
  }, [environment]);

  useEffect(() => {
    if (!selectedKey || inventory.status !== 'success') {
      setDetailState({ status: 'idle', record: null, error: null });
      return undefined;
    }

    const controller = new AbortController();
    setDetailState({ status: 'loading', record: null, error: null });
    loadMonitoringResourceDetail({
      resource: 'services',
      id: selectedKey,
      signal: controller.signal,
    })
      .then(({ record, warnings }) => setDetailState({
        status: 'success',
        record,
        warnings,
        error: null,
      }))
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        setDetailState({ status: 'error', record: null, error });
      });

    return () => controller.abort();
  }, [selectedKey, inventory.status, detailRevision]);

  const refresh = () => {
    inventory.reload();
    overview.reload();
    setDetailRevision((value) => value + 1);
  };

  const unavailable = inventory.status === 'disabled';
  const requestError = inventory.error?.message ?? 'Backend API request failed.';

  return (
    <DashboardLayout
      activePage="services"
      title="Dịch vụ"
      onRefresh={refresh}
      dataSource={dataSource}
      alerts={[]}
    >
      <div className="iw-page iw-monitor-page iw-service-page">
        <div className="iw-banner" role="status">
          <Icon name="shield" size={17} />
          <span><b>BACKEND SERVICE DASHBOARD</b> — Không thay dữ liệu API lỗi hoặc thiếu bằng mock data.</span>
          <span className="iw-banner-right">INFRAWATCH / M04</span>
        </div>
        <PageHeading
          eyebrow="INFRAWATCH / OPERATIONS / SERVICES"
          title="Giám sát"
          highlight="dịch vụ"
          description="Tình trạng, danh mục và liên kết dịch vụ theo môi trường đã chọn."
          action={<button className="iw-outline-btn" type="button" onClick={refresh}><Icon name="activity" size={16} /> Làm mới</button>}
        />

        <section className="iw-summary-grid iw-service-summary" aria-label="Tổng quan trạng thái dịch vụ">
          {SUMMARY_CARDS.map((card) => {
            const value = Number.isInteger(summary?.[card.key]) ? summary[card.key] : '—';
            const summaryDetail = overview.status === 'loading'
              ? 'Đang tải summary API'
              : overview.status === 'error'
                ? 'Summary API không khả dụng'
                : summary
                  ? `Backend summary · ${environment}`
                  : 'Backend chưa cung cấp summary';
            return (
              <SummaryStat
                key={card.key}
                label={card.label}
                value={value}
                detail={summaryDetail}
                icon={card.icon}
                tone={card.tone}
              />
            );
          })}
        </section>
        {overview.status === 'error' && (
          <div className="iw-service-summary-warning" role="status">
            Không tải được số liệu tổng quan dịch vụ: {overview.error?.message ?? 'Monitoring overview unavailable.'}
          </div>
        )}
        {warnings.length > 0 && (
          <div className="iw-service-summary-warning" role="status">
            {warnings.map((warning) => warning.message).join(' ')}
          </div>
        )}

        {inventory.status === 'loading' && <LoadingState label="Đang tải dịch vụ từ Backend…" />}
        {unavailable && (
          <ErrorState
            title="Backend API chưa được cấu hình"
            message="VITE_API_BASE_URL chưa được cấu hình. Dịch vụ không thể tải; không hiển thị dữ liệu demo."
            onRetry={refresh}
          />
        )}
        {inventory.status === 'error' && (
          <ErrorState
            title="Không thể tải dịch vụ"
            message={requestError}
            onRetry={refresh}
          />
        )}

        {inventory.status === 'success' && (
          <>
            <section className="iw-service-workspace">
              <div className="iw-panel iw-service-list-panel">
                <div className="iw-panel-head iw-panel-head--wrap">
                  <div>
                    <div className="iw-section-eyebrow">BACKEND INVENTORY</div>
                    <h3>Danh sách dịch vụ</h3>
                    <p>
                      {inventory.data.pagination.total_items} dịch vụ ·{' '}
                      {totalPages === 0 ? 'không có trang dữ liệu' : `trang ${inventory.data.pagination.page}/${totalPages}`}
                    </p>
                  </div>
                  <div className="iw-monitor-tools iw-service-filters">
                    <label className="iw-search">
                      <Icon name="search" size={16} />
                      <input
                        aria-label="Tìm dịch vụ"
                        placeholder="Tên hoặc endpoint..."
                        value={query}
                        onChange={(event) => {
                          setQuery(event.target.value);
                          setPage(1);
                          setSelectedId(null);
                        }}
                      />
                    </label>
                    <label className="iw-filter-select">
                      <span className="visually-hidden">Lọc trạng thái dịch vụ</span>
                      <select aria-label="Lọc trạng thái dịch vụ" value={status} onChange={(event) => {
                        setStatus(event.target.value);
                        setPage(1);
                        setSelectedId(null);
                      }}>
                        <option value="all">Tất cả trạng thái</option>
                        {config.statuses.map((item) => <option value={item} key={item}>{item}</option>)}
                      </select>
                    </label>
                    <label className="iw-filter-select">
                      <span className="visually-hidden">Lọc giao thức</span>
                      <select aria-label="Lọc giao thức" value={protocol} onChange={(event) => {
                        setProtocol(event.target.value);
                        setPage(1);
                        setSelectedId(null);
                      }}>
                        <option value="all">Tất cả protocol</option>
                        {config.protocols.map((item) => <option value={item} key={item}>{item}</option>)}
                      </select>
                    </label>
                    <label className="iw-filter-select">
                      <span className="visually-hidden">Sắp xếp dịch vụ</span>
                      <select aria-label="Sắp xếp dịch vụ" value={sort} onChange={(event) => {
                        setSort(event.target.value);
                        setPage(1);
                        setSelectedId(null);
                      }}>
                        <option value="name">Tên dịch vụ</option>
                        <option value="status">Trạng thái</option>
                        <option value="created_at">Ngày tạo</option>
                      </select>
                    </label>
                  </div>
                </div>
                <div className="iw-service-list" aria-live="polite">
                  {records.map((service) => (
                    <button
                      type="button"
                      className={`iw-service-card ${selectedKey === service.id ? 'is-selected' : ''}`}
                      key={service.id ?? service.name}
                      onClick={() => setSelectedId(service.id)}
                      aria-pressed={selectedKey === service.id}
                    >
                      <span className="iw-monitor-entity-icon iw-monitor-entity-icon--service"><Icon name="activity" size={18} /></span>
                      <span className="iw-service-card-main">
                        <strong>{displayValue(service.name, 'Unnamed service')}</strong>
                        <small>{displayValue(service.endpointUrl, 'Endpoint chưa được cung cấp')}</small>
                      </span>
                      <span className="iw-service-card-meta">
                        <span>{displayValue(service.protocol, 'Protocol chưa rõ')}</span>
                        <small>{service.openAlertCount == null ? 'Alert count không khả dụng' : `${service.openAlertCount} alert(s)`}</small>
                      </span>
                      <StatusBadge state={service.status ?? 'UNKNOWN'} />
                    </button>
                  ))}
                  {records.length === 0 && (
                    <div className="iw-monitor-empty iw-monitor-empty--inline" role="status">
                      <Icon name="search" size={22} />
                      <strong>Chưa có dịch vụ phù hợp</strong>
                      <span>Không có bản ghi cho bộ lọc hiện tại; thử đổi từ khóa, protocol hoặc trạng thái.</span>
                    </div>
                  )}
                </div>
                <div className="iw-table-footer">
                  <span>Hiển thị {records.length} / {inventory.data.pagination.total_items} dịch vụ</span>
                  <span className="iw-api-pagination">
                    <button type="button" disabled={page <= 1} onClick={() => setPage((value) => value - 1)}>Trước</button>
                    <button type="button" disabled={page >= totalPages || totalPages === 0} onClick={() => setPage((value) => value + 1)}>Sau</button>
                  </span>
                </div>
              </div>
              <ServiceDetails service={selectedService} detailState={detailState} />
            </section>
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
