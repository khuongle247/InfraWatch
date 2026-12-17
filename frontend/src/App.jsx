import React from 'react';
import Overview from './pages/Overview.jsx';
import Hosts from './pages/Hosts.jsx';
import Containers from './pages/Containers.jsx';
import Services from './pages/Services.jsx';
import Alerts from './pages/Alerts.jsx';
import Environments from './pages/Environments.jsx';
import useDashboardRoute from './hooks/useDashboardRoute.js';
import { EnvironmentFilterProvider } from './contexts/EnvironmentFilterContext.jsx';
import './styles/overview.css';
import './styles/monitoring.css';
import './styles/w04-refresh.css';

const DASHBOARD_PAGES = {
  overview: Overview,
  environments: Environments,
  hosts: Hosts,
  containers: Containers,
  services: Services,
  alerts: Alerts,
};

export default function App() {
  const page = useDashboardRoute();
  const Page = DASHBOARD_PAGES[page];
  return (
    <EnvironmentFilterProvider>
      <Page />
    </EnvironmentFilterProvider>
  );
}
