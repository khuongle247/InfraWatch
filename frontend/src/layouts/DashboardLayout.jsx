import { useEffect, useState } from 'react';
import { Button } from '../components/common/Button.jsx';
import { StatusBadge } from '../components/common/StatusBadge.jsx';

export function DashboardLayout({ routes, activePath, children }) {
  const [navigationOpen, setNavigationOpen] = useState(false);

  function closeNavigation() {
    setNavigationOpen(false);
  }

  useEffect(() => {
    window.addEventListener('hashchange', closeNavigation);
    return () => window.removeEventListener('hashchange', closeNavigation);
  }, []);

  return (
    <div className="app-shell">
      <header className="topbar">
        <Button
          className="menu-toggle"
          aria-label={navigationOpen ? 'Close navigation' : 'Open navigation'}
          aria-expanded={navigationOpen}
          aria-controls="primary-navigation"
          onClick={() => setNavigationOpen((isOpen) => !isOpen)}
        >
          <span aria-hidden="true">{navigationOpen ? '×' : '☰'}</span>
        </Button>
        <a className="brand" href="#/" onClick={closeNavigation}>
          <span className="brand-mark" aria-hidden="true">IW</span>
          <span>
            <strong>InfraWatch</strong>
            <small>Infrastructure operations</small>
          </span>
        </a>
        <div className="topbar-meta">
          <span className="topbar-caption">Dashboard foundation</span>
          <StatusBadge status="foundation" label="W06" />
        </div>
      </header>

      <div className="workspace">
        <nav
          id="primary-navigation"
          className={`sidebar${navigationOpen ? ' sidebar-open' : ''}`}
          aria-label="Primary navigation"
        >
          <p className="nav-section-label">Workspace</p>
          {routes.map(({ path, label }) => (
            <a
              key={path}
              className={`nav-link${activePath === path ? ' nav-link-active' : ''}`}
              href={`#${path}`}
              aria-current={activePath === path ? 'page' : undefined}
              onClick={closeNavigation}
            >
              <span className="nav-indicator" aria-hidden="true" />
              {label}
            </a>
          ))}
          <div className="sidebar-note">
            <span className="sidebar-note-icon" aria-hidden="true">i</span>
            <p>Dashboard structure is ready. Monitoring data will be connected in a later phase.</p>
          </div>
        </nav>

        {navigationOpen && (
          <button className="navigation-backdrop" type="button" aria-label="Close navigation" onClick={closeNavigation} />
        )}

        <main className="main-content" id="main-content">
          {children}
          <footer className="page-footer">
            <span>InfraWatch</span>
            <span>Monitoring views are not connected to live data in this foundation build.</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
