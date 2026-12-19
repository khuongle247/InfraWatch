import React, { useMemo, useState } from 'react';
import DashboardLayout from '../layouts/DashboardLayout.jsx';
import DemoBanner from '../components/common/DemoBanner.jsx';
import { ErrorState } from '../components/common/ErrorState.jsx';
import Icon from '../components/common/Icon.jsx';
import { LoadingState } from '../components/common/LoadingState.jsx';
import PageHeading from '../components/common/PageHeading.jsx';
import StatusBadge from '../components/common/StatusBadge.jsx';
import { useEnvironmentFilter } from '../contexts/EnvironmentFilterContext.jsx';
import useEnvironmentTopology from '../hooks/useEnvironmentTopology.js';
import {
  ENVIRONMENT_KIND_OPTIONS,
} from '../services/environmentService.js';
import { filterEnvironmentInventory } from '../utils/environmentFilters.js';
import '../styles/environments.css';

const KIND_DETAILS = {
  local: {
    label: 'Local',
    description: 'Local lab environment',
    icon: 'server',
    tone: 'blue',
  },
  cloud: {
    label: 'Cloud Simulation',
    description: 'Logical instances in the local simulation',
    icon: 'network',
    tone: 'mint',
  },
  dc: {
    label: 'Data Center',
    description: 'Simulated on-premises nodes',
    icon: 'database',
    tone: 'amber',
  },
};

const STATUS_OPTIONS = [
  { value: 'all', label: 'All statuses' },
  { value: 'UP', label: 'Online' },
  { value: 'DOWN', label: 'Offline' },
  { value: 'WARNING', label: 'Warning' },
  { value: 'UNKNOWN', label: 'Unknown' },
];

const STATUS_LABELS = {
  UP: 'Online',
  DOWN: 'Offline',
  WARNING: 'Warning',
  UNKNOWN: 'Unknown',
};

function EnvironmentStatus({ status }) {
  return <StatusBadge state={status} >{STATUS_LABELS[status] ?? 'Unknown'}</StatusBadge>;
}

function KindSummary({ kind, environments, active }) {
  const details = KIND_DETAILS[kind];
  const totalNodes = environments.reduce((total, environment) => total + environment.nodes.length, 0);
  const counts = environments.reduce((result, environment) => ({
    up: result.up + environment.nodeCounts.up,
    down: result.down + environment.nodeCounts.down,
    unknown: result.unknown + environment.nodeCounts.unknown,
  }), { up: 0, down: 0, unknown: 0 });
  const status = environments.length
    ? environments.some((environment) => environment.status === 'WARNING')
      ? 'WARNING'
      : environments.every((environment) => environment.status === 'UP')
        ? 'UP'
        : environments.every((environment) => environment.status === 'DOWN')
          ? 'DOWN'
          : environments.every((environment) => environment.status === 'UNKNOWN')
            ? 'UNKNOWN'
            : counts.down > 0
              ? 'WARNING'
              : 'UP'
    : 'UNKNOWN';

  return (
    <article className={`iw-env-kind-card iw-env-kind-card--${details.tone}${active ? ' is-active' : ''}`}>
      <div className="iw-env-kind-card-head">
        <span className="iw-env-kind-icon"><Icon name={details.icon} size={19} /></span>
        <EnvironmentStatus status={status} />
      </div>
      <div className="iw-env-kind-copy">
        <span>{details.label}</span>
        <strong>{totalNodes}</strong>
        <small>{environments.length ? `${environments.length} environment · ${details.description}` : 'No environment record returned by API'}</small>
      </div>
      <div className="iw-env-kind-counts" aria-label={`${counts.up} online, ${counts.down} offline, ${counts.unknown} unknown`}>
        <span><i className="is-online" />{counts.up} Online</span>
        <span><i className="is-offline" />{counts.down} Offline</span>
        <span><i className="is-unknown" />{counts.unknown} Unknown</span>
      </div>
    </article>
  );
}

function NodeTreeItem({ node, kind, selected, onSelect }) {
  const nodeLabel = kind === 'cloud' ? 'Logical instance' : 'Node';
  return (
    <button
      className={`iw-env-tree-node${selected ? ' is-selected' : ''}`}
      type="button"
      onClick={() => onSelect(node.id)}
      aria-pressed={selected}
    >
      <span className="iw-env-tree-node-icon"><Icon name={kind === 'cloud' ? 'network' : 'server'} size={16} /></span>
      <span className="iw-env-tree-node-copy">
        <strong>{node.nodeId}</strong>
        <small>{nodeLabel} · {node.hostname}</small>
      </span>
      <EnvironmentStatus status={node.status} />
      <Icon name="chevron" size={15} className="iw-env-tree-chevron" />
    </button>
  );
}

function TopologyGroup({ label, metadata, children, level = 0 }) {
  return (
    <details className={`iw-env-tree-group iw-env-tree-group--level-${level}`} open>
      <summary>
        <Icon name={level === 0 ? 'network' : 'database'} size={15} />
        <span>{label}</span>
        {metadata && <small>{metadata}</small>}
      </summary>
      <div className="iw-env-tree-children">{children}</div>
    </details>
  );
}

function EnvironmentTopology({ environment, nodes, selectedId, onSelect }) {
  const kind = environment.kind;

  if (kind === 'local' || kind === 'other') {
    return (
      <div className="iw-env-tree-nodes">
        {nodes.map((node) => (
          <NodeTreeItem key={node.id} node={node} kind={kind} selected={node.id === selectedId} onSelect={onSelect} />
        ))}
      </div>
    );
  }

  if (kind === 'cloud') {
    const providers = nodes.reduce((groups, node) => {
      const key = node.provider || 'Provider metadata not supplied';
      groups.set(key, [...(groups.get(key) ?? []), node]);
      return groups;
    }, new Map());

    return [...providers.entries()].map(([provider, providerNodes]) => {
      const regions = providerNodes.reduce((groups, node) => {
        const key = node.region || 'Region metadata not supplied';
        groups.set(key, [...(groups.get(key) ?? []), node]);
        return groups;
      }, new Map());

      return (
        <TopologyGroup key={provider} label={provider} metadata="Provider" level={0}>
          {[...regions.entries()].map(([region, regionNodes]) => {
            const zones = regionNodes.reduce((groups, node) => {
              const key = node.zone || 'Zone metadata not supplied by API';
              groups.set(key, [...(groups.get(key) ?? []), node]);
              return groups;
            }, new Map());

            return (
              <TopologyGroup key={region} label={region} metadata="Region" level={1}>
                {[...zones.entries()].map(([zone, zoneNodes]) => (
                  <TopologyGroup key={zone} label={zone} metadata="Zone" level={2}>
                    {zoneNodes.map((node) => (
                      <NodeTreeItem key={node.id} node={node} kind={kind} selected={node.id === selectedId} onSelect={onSelect} />
                    ))}
                  </TopologyGroup>
                ))}
              </TopologyGroup>
            );
          })}
        </TopologyGroup>
      );
    });
  }

  const sites = nodes.reduce((groups, node) => {
    const key = node.site || environment.metadata.dc || 'Site / DC metadata not supplied';
    groups.set(key, [...(groups.get(key) ?? []), node]);
    return groups;
  }, new Map());

  return [...sites.entries()].map(([site, siteNodes]) => {
    const rooms = siteNodes.reduce((groups, node) => {
      const key = node.room || 'Room metadata not supplied';
      groups.set(key, [...(groups.get(key) ?? []), node]);
      return groups;
    }, new Map());

    return (
      <TopologyGroup key={site} label={site} metadata="Site / DC" level={0}>
        {[...rooms.entries()].map(([room, roomNodes]) => {
          const racks = roomNodes.reduce((groups, node) => {
            const key = node.rack || 'Rack metadata not supplied';
            groups.set(key, [...(groups.get(key) ?? []), node]);
            return groups;
          }, new Map());

          return (
            <TopologyGroup key={room} label={room} metadata="Room" level={1}>
              {[...racks.entries()].map(([rack, rackNodes]) => (
                <TopologyGroup key={rack} label={rack} metadata="Rack" level={2}>
                  {rackNodes.map((node) => (
                    <NodeTreeItem key={node.id} node={node} kind={kind} selected={node.id === selectedId} onSelect={onSelect} />
                  ))}
                </TopologyGroup>
              ))}
            </TopologyGroup>
          );
        })}
      </TopologyGroup>
    );
  });
}

function NodeDetails({ environment, node }) {
  if (!environment || !node) {
    return (
      <section className="iw-panel iw-env-detail iw-monitor-empty" role="status">
        <Icon name="server" size={25} />
        <strong>No topology entity selected</strong>
        <span>Select a node or logical instance to inspect its available metadata.</span>
      </section>
    );
  }

  const metadataRows = [
    ['Environment', environment.name],
    ['Environment type', environment.type],
    ['Provider', node.provider],
    ['Region', node.region],
    ['Zone', node.zone],
    ['Site / Data Center', node.site],
    ['Room', node.room],
    ['Rack', node.rack],
    ['IP address', node.ipAddress],
    ['Operating system', node.osInfo],
    ['Last seen', node.lastSeenAt ? new Date(node.lastSeenAt).toLocaleString() : null],
  ];

  return (
    <section className="iw-panel iw-env-detail" aria-labelledby="iw-env-detail-title">
      <div className="iw-panel-head">
        <div>
          <div className="iw-section-eyebrow">SELECTED TOPOLOGY ENTITY</div>
          <h3 id="iw-env-detail-title">{node.nodeId}</h3>
          <p>{node.hostname} · {environment.name}</p>
        </div>
        <EnvironmentStatus status={node.status} />
      </div>
      <dl className="iw-env-detail-meta">
        {metadataRows.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value ?? <span className="iw-env-missing">Not provided</span>}</dd>
          </div>
        ))}
      </dl>
      <div className="iw-env-detail-services">
        <h4>Related services</h4>
        {node.services.length ? (
          node.services.map((service) => (
            <div className="iw-env-service" key={service.id}>
              <span><Icon name="activity" size={15} />{service.name}</span>
              <StatusBadge state={service.status} />
            </div>
          ))
        ) : (
          <p>No related services were returned for this node.</p>
        )}
      </div>
    </section>
  );
}

function EnvironmentFilters({
  environment,
  setEnvironment,
  status,
  setStatus,
  search,
  setSearch,
}) {
  return (
    <section className="iw-env-filters" aria-label="Environment and topology filters">
      <div className="iw-env-kind-tabs" role="group" aria-label="Filter by environment">
        {ENVIRONMENT_KIND_OPTIONS.map((option) => (
          <button
            type="button"
            key={option.value}
            className={environment === option.value ? 'is-active' : ''}
            aria-pressed={environment === option.value}
            onClick={() => setEnvironment(option.value)}
          >
            {option.label}
          </button>
        ))}
      </div>
      <label className="iw-env-search iw-search">
        <Icon name="search" size={16} />
        <input
          aria-label="Search environments and topology"
          placeholder="Search environment, node, rack or service..."
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </label>
      <label className="iw-filter-select">
        <span className="visually-hidden">Filter by environment or node status</span>
        <select aria-label="Filter by status" value={status} onChange={(event) => setStatus(event.target.value)}>
          {STATUS_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      </label>
    </section>
  );
}

function EnvironmentWorkspace({ environments, source, warnings }) {
  const { environment, setEnvironment } = useEnvironmentFilter();
  const [status, setStatus] = useState('all');
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState('');
  const query = search.trim();
  const filteredEnvironments = useMemo(
    () => filterEnvironmentInventory(environments, environment, status, query),
    [environments, environment, status, query],
  );
  const kindsToShow = environment === 'all'
    ? ['local', 'cloud', 'dc']
    : [environment];
  const visibleKinds = kindsToShow.map((kind) => ({
    kind,
    environments: filteredEnvironments.filter((item) => item.kind === kind),
  }));
  const flattenedNodes = filteredEnvironments.flatMap((item) => (
    item.nodes.map((node) => ({ environment: item, node }))
  ));
  const selected = flattenedNodes.find(({ node }) => node.id === selectedId) ?? flattenedNodes[0] ?? null;

  return (
    <>
      <EnvironmentFilters
        environment={environment}
        setEnvironment={setEnvironment}
        status={status}
        setStatus={setStatus}
        search={search}
        setSearch={setSearch}
      />

      <section className="iw-env-kind-grid" aria-label="Environment overview">
        {visibleKinds.map(({ kind, environments: items }) => (
          <KindSummary
            key={kind}
            kind={kind}
            environments={items}
            active={environment === kind}
          />
        ))}
      </section>

      {warnings.length > 0 && (
        <div className="iw-env-api-warnings" role="status">
          <Icon name="activity" size={17} />
          <div>
            <strong>Some topology data could not be loaded</strong>
            {warnings.map((warning, index) => <p key={`${warning.code}-${index}`}>{warning.message}</p>)}
          </div>
        </div>
      )}

      <section className="iw-env-workspace" aria-label="Environment topology">
        <div className="iw-panel iw-env-tree-panel">
          <div className="iw-panel-head iw-panel-head--wrap">
            <div>
              <div className="iw-section-eyebrow">ENVIRONMENT TOPOLOGY</div>
              <h3>Infrastructure hierarchy</h3>
              <p>Expand a branch and select an instance or node to inspect its metadata.</p>
            </div>
            <span className="iw-env-source-pill">{source === 'api' ? 'BACKEND API' : 'DEMO · MOCK DATA'}</span>
          </div>
          <div className="iw-env-tree">
            {filteredEnvironments.map((item) => {
              const { nodes } = item;
              return (
                <details className="iw-env-tree-environment" key={item.id} open>
                  <summary>
                    <Icon name={KIND_DETAILS[item.kind]?.icon ?? 'server'} size={17} />
                    <span className="iw-env-tree-env-copy">
                      <strong>{item.name}</strong>
                      <small>{KIND_DETAILS[item.kind]?.label ?? 'On-premises · unclassified'} · {item.type}</small>
                    </span>
                    <EnvironmentStatus status={item.status} />
                    <span className="iw-env-tree-count">{item.nodeCounts.total} nodes</span>
                  </summary>
                  <div className="iw-env-tree-branches">
                    {nodes.length ? (
                      <EnvironmentTopology
                        environment={item}
                        nodes={nodes}
                        selectedId={selected?.node.id}
                        onSelect={setSelectedId}
                      />
                    ) : (
                      <div className="iw-env-no-nodes">
                        {item.nodes.length
                          ? 'No nodes match the current search or status filters.'
                          : 'No node records are available for this environment.'}
                      </div>
                    )}
                  </div>
                </details>
              );
            })}
            {filteredEnvironments.length === 0 && (
              <div className="iw-monitor-empty iw-monitor-empty--inline" role="status">
                <Icon name="search" size={22} />
                <strong>No environments match these filters</strong>
                <span>Try another environment, status or search term.</span>
              </div>
            )}
          </div>
          <div className="iw-table-footer">
            <span>{filteredEnvironments.length} environments · {flattenedNodes.length} visible nodes</span>
            <span>{source === 'api' ? 'API INVENTORY' : 'ILLUSTRATIVE FIXTURE'}</span>
          </div>
        </div>

        <NodeDetails environment={selected?.environment} node={selected?.node} />
      </section>
      <p className="iw-monitor-footer-note">
        {source === 'api'
          ? 'Topology labels are shown only when returned by the Backend. Missing zone/room metadata is not inferred.'
          : 'DEMO ONLY · Cloud instances and data-center nodes are logical lab fixtures, not physical infrastructure.'}
      </p>
    </>
  );
}

export default function Environments() {
  const { status, data, error, reload } = useEnvironmentTopology();
  const source = data?.source ?? 'api';
  const headerDataSource = status === 'success' ? source : status;

  return (
    <DashboardLayout
      activePage="environments"
      title="Environments"
      onRefresh={reload}
      dataSource={headerDataSource}
    >
      <div className="iw-page iw-env-page">
        <DemoBanner>
          {status === 'loading'
            ? <><b>ENVIRONMENT INVENTORY</b> — Loading topology data.</>
            : status === 'error'
              ? <><b>BACKEND API ERROR</b> — No demo fallback was substituted.</>
              : data.source === 'demo'
                ? <><b>DEMO / MOCK DATA</b> — Cloud and Data Center nodes represent logical lab objects only.</>
                : <><b>ENVIRONMENT INVENTORY</b> — Status and topology are based on Backend API responses.</>}
        </DemoBanner>
        <PageHeading
          eyebrow="INFRAWATCH / INFRASTRUCTURE / ENVIRONMENTS"
          title="Environments &"
          highlight="topology"
          description="Explore environment inventory and the placement of logical instances and nodes."
          action={<span className="iw-monitor-snapshot"><Icon name="network" size={15} /> IF-016</span>}
        />
        {status === 'loading' && <LoadingState label="Loading environments and topology..." />}
        {status === 'error' && (
          <ErrorState
            title="Unable to load environment topology"
            message={error?.message ?? 'The environment inventory request failed.'}
            onRetry={reload}
          />
        )}
        {status === 'success' && (
          <EnvironmentWorkspace
            environments={data.environments}
            source={source}
            warnings={data.warnings}
          />
        )}
      </div>
    </DashboardLayout>
  );
}
