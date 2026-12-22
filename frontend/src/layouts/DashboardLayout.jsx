import React, { useEffect, useState } from 'react';
import Icon from '../components/common/Icon.jsx';
import Header from './Header.jsx';
import Sidebar from './Sidebar.jsx';
import { useEnvironmentFilter } from '../contexts/EnvironmentFilterContext.jsx';
import { filterByEnvironment } from '../utils/environments.js';

export default function DashboardLayout({
  activePage,
  title,
  alerts = [],
  onRefresh,
  dataSource = 'demo',
  children,
}) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [bellOpen, setBellOpen] = useState(false);
  const [notice, setNotice] = useState('');
  const { environment } = useEnvironmentFilter();
  const visibleAlerts = filterByEnvironment(alerts, environment);

  useEffect(() => {
    if (!notice) return undefined;
    const timeout = window.setTimeout(() => setNotice(''), 3600);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  const refresh = () => {
    onRefresh?.();
    setNotice(onRefresh
      ? 'Đã yêu cầu tải lại dữ liệu.'
      : 'Đã làm mới dữ liệu mô phỏng — chưa kết nối API.');
  };

  return (
    <div className="iw-app">
      <Sidebar
        activePage={activePage}
        mobileOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
        onNotify={setNotice}
      />
      <main className="iw-main">
        <Header
          title={title}
          alerts={visibleAlerts}
          bellOpen={bellOpen}
          onToggleBell={() => setBellOpen((open) => !open)}
          onOpenMenu={() => setMobileOpen(true)}
          onRefresh={refresh}
          dataSource={dataSource}
        />
        {children}
      </main>
      {notice && (
        <div className="iw-toast" role="status">
          <Icon name="check" size={17} />
          {notice}
          <button type="button" aria-label="Đóng thông báo" onClick={() => setNotice('')}>
            <Icon name="close" size={16} />
          </button>
        </div>
      )}
    </div>
  );
}
