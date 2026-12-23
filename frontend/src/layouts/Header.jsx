import React from 'react';
import Icon from '../components/common/Icon.jsx';
import EnvironmentFilter from '../components/common/EnvironmentFilter.jsx';

function NotificationMenu({ alerts, isDemo }) {
  return (
    <div className="iw-bell-menu">
      <div className="iw-bell-menu-head">
        <strong>{isDemo ? 'Cảnh báo mô phỏng' : 'Cảnh báo hiện hành'}</strong>
        <span>{alerts.length} events</span>
      </div>
      {alerts.map((alert) => (
        <div className="iw-bell-menu-item" key={`${alert.host}-${alert.title}`}>
          <span className={`iw-alert-mini iw-alert-mini--${alert.severity.toLowerCase()}`} />
          <div><strong>{alert.title}</strong><small>{alert.host} · {alert.when}</small></div>
        </div>
      ))}
    </div>
  );
}

const DATA_SOURCE_LABELS = {
  api: 'BACKEND API',
  demo: 'DEMO · MOCK DATA',
  error: 'BACKEND API UNAVAILABLE',
  loading: 'CONNECTING BACKEND',
};

export default function Header({
  title,
  alerts,
  bellOpen,
  onToggleBell,
  onOpenMenu,
  onRefresh,
  dataSource = 'demo',
}) {
  const showNotifications = dataSource === 'demo' || alerts.length > 0;

  return (
    <header className="iw-topbar">
      <div className="iw-breadcrumb">
        <button className="iw-menu-btn" type="button" onClick={onOpenMenu} aria-label="Mở menu">
          <Icon name="bars" />
        </button>
        <span className="iw-overline">WORKSPACE</span>
        <Icon name="chevron" size={15} />
        <strong>{title}</strong>
      </div>
      <EnvironmentFilter />
      <div className="iw-top-actions">
        <span className={`iw-mock-pill iw-mock-pill--${dataSource}`}>
          <i /> {DATA_SOURCE_LABELS[dataSource] ?? DATA_SOURCE_LABELS.demo}
        </span>
        <span className="iw-top-divider" />
        {showNotifications && (
          <div className="iw-bell-wrap">
            <button
              className="iw-icon-btn iw-notify-btn"
              type="button"
              aria-label={dataSource === 'demo' ? 'Xem cảnh báo mô phỏng' : 'Xem cảnh báo'}
              aria-expanded={bellOpen}
              onClick={onToggleBell}
            >
              <Icon name="bell" size={19} />
              {alerts.length > 0 && <i />}
            </button>
            {bellOpen && <NotificationMenu alerts={alerts} isDemo={dataSource === 'demo'} />}
          </div>
        )}
        <button className="iw-refresh" type="button" onClick={onRefresh}>
          <Icon name="refresh" size={17} />
          <span>Làm mới</span>
        </button>
      </div>
    </header>
  );
}
