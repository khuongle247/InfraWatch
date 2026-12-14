import { useEffect, useState } from 'react';
import {
  AlertIncidentsPage,
  ContainersPage,
  EnvironmentsPage,
  HostsPage,
  OverviewPage,
  ServicesPage,
} from './pages/Pages.jsx';
import { DashboardLayout } from './layouts/DashboardLayout.jsx';
import { PageHeader } from './components/common/PageHeader.jsx';
import { EmptyState } from './components/common/EmptyState.jsx';
import { dashboardRoutes, findDashboardRoute } from './routes/index.js';
import './styles/app.css';

const pageComponents = {
  overview: OverviewPage,
  environments: EnvironmentsPage,
  hosts: HostsPage,
  containers: ContainersPage,
  services: ServicesPage,
  alerts: AlertIncidentsPage,
};

function readPath() {
  const hashPath = window.location.hash.startsWith('#/')
    ? window.location.hash.slice(1)
    : '/';
  const normalizedPath = hashPath.replace(/\/+$/, '') || '/';
  return normalizedPath;
}

function App() {
  const [path, setPath] = useState(readPath);

  useEffect(() => {
    const handleNavigation = () => setPath(readPath());
    window.addEventListener('hashchange', handleNavigation);
    return () => window.removeEventListener('hashchange', handleNavigation);
  }, []);

  const route = findDashboardRoute(path);

  if (!route) {
    return (
      <DashboardLayout routes={dashboardRoutes} activePath={path}>
        <PageHeader title="Page not found" description="This destination is not part of the InfraWatch dashboard." />
        <EmptyState
          title="Choose a dashboard section"
          description="Use the navigation to open Overview, Environments, Hosts, Containers, Services or Alerts."
          actionLabel="Go to overview"
          actionHref="#/"
        />
      </DashboardLayout>
    );
  }

  const Page = pageComponents[route.page];

  return (
    <DashboardLayout routes={dashboardRoutes} activePath={route.path}>
      <Page />
    </DashboardLayout>
  );
}

export default App;
