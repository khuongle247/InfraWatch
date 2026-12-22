import { Card } from '../components/common/Card.jsx';
import { EmptyState } from '../components/common/EmptyState.jsx';
import { PageHeader } from '../components/common/PageHeader.jsx';

const dashboardSections = [
  {
    href: '#/environments',
    title: 'Environments',
    description: 'Browse cloud and on-premises environments.',
    icon: '01',
  },
  {
    href: '#/nodes',
    title: 'Hosts / Nodes',
    description: 'Review host inventory and node status.',
    icon: '02',
  },
  {
    href: '#/containers',
    title: 'Containers / Instances',
    description: 'Inspect container inventory and runtime state.',
    icon: '03',
  },
  {
    href: '#/services',
    title: 'Services',
    description: 'Track registered services and availability.',
    icon: '04',
  },
  {
    href: '#/alerts',
    title: 'Alerts / Incidents',
    description: 'Review active alerts and incident records.',
    icon: '05',
  },
];

export function OverviewPage() {
  return (
    <>
      <PageHeader
        title="Overview"
        description="A unified starting point for your infrastructure monitoring workspace."
      />
      <Card className="overview-intro">
        <div>
          <p className="eyebrow">MONITORING WORKSPACE</p>
          <h2>One place to understand your infrastructure</h2>
          <p>
            The dashboard structure is in place. Live metrics and inventory are intentionally
            not requested in this foundation phase.
          </p>
        </div>
        <div className="overview-orbit" aria-hidden="true"><span>IW</span></div>
      </Card>
      <div className="section-heading">
        <div>
          <h2>Monitoring areas</h2>
          <p>Open a section to explore its dashboard view.</p>
        </div>
      </div>
      <div className="section-grid">
        {dashboardSections.map(({ href, title, description, icon }) => (
          <Card className="section-card" key={href}>
            <a href={href} className="section-card-link">
              <span className="section-icon">{icon}</span>
              <span className="section-card-arrow" aria-hidden="true">↗</span>
              <h3>{title}</h3>
              <p>{description}</p>
            </a>
          </Card>
        ))}
      </div>
      <EmptyState
        title="No monitoring data loaded"
        description="Overview metrics will appear here after the monitoring API integration is introduced."
      />
    </>
  );
}

function ResourcePage({ title, description, emptyTitle, emptyDescription }) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card className="resource-card">
        <div className="resource-card-heading">
          <div>
            <p className="eyebrow">INVENTORY</p>
            <h2>{title}</h2>
          </div>
          <span className="resource-placeholder">Awaiting data</span>
        </div>
        <EmptyState title={emptyTitle} description={emptyDescription} />
      </Card>
    </>
  );
}

export function EnvironmentsPage() {
  return (
    <ResourcePage
      title="Environments"
      description="Explore the environments that group your monitored infrastructure."
      emptyTitle="No environments to show"
      emptyDescription="Environment records will be displayed here when this view is connected to the API."
    />
  );
}

export function HostsPage() {
  return (
    <ResourcePage
      title="Hosts / Nodes"
      description="Monitor host inventory and node availability across your infrastructure."
      emptyTitle="No hosts or nodes to show"
      emptyDescription="Host inventory is not loaded in this foundation build."
    />
  );
}

export function ContainersPage() {
  return (
    <ResourcePage
      title="Containers / Instances"
      description="Review container inventory and runtime health."
      emptyTitle="No containers or instances to show"
      emptyDescription="Container inventory is not loaded in this foundation build."
    />
  );
}

export function ServicesPage() {
  return (
    <ResourcePage
      title="Services"
      description="Keep an eye on registered services and their availability."
      emptyTitle="No services to show"
      emptyDescription="Service records are not loaded in this foundation build."
    />
  );
}

export function AlertIncidentsPage() {
  return (
    <ResourcePage
      title="Alerts / Incidents"
      description="Review infrastructure alerts and incident activity."
      emptyTitle="No alerts or incidents to show"
      emptyDescription="Alert and incident data is not loaded in this foundation build."
    />
  );
}
