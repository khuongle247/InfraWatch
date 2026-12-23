import { HOSTS, SERVICES } from '../data/monitoringDemo.js';
import { API_BASE_URL, apiClient, ApiError } from './apiClient.js';

const PAGE_SIZE = 100;
const ENVIRONMENT_KINDS = ['local', 'cloud', 'dc'];

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function responseData(response, expectedType, endpoint) {
  if (!isRecord(response) || !Array.isArray(response.data)) {
    throw new ApiError(`Unexpected response from ${endpoint}.`, {
      code: 'INVALID_API_RESPONSE',
    });
  }
  if (expectedType && response.data.some((item) => !isRecord(item))) {
    throw new ApiError(`Unexpected item in response from ${endpoint}.`, {
      code: 'INVALID_API_RESPONSE',
    });
  }
  return response.data;
}

export async function fetchEnvironmentCollection(client, path, signal, warningSink = []) {
  const rows = [];
  let page = 1;
  let totalPages = 1;

  do {
    const separator = path.includes('?') ? '&' : '?';
    const endpoint = `${path}${separator}page=${page}&page_size=${PAGE_SIZE}`;
    const response = await client.request(endpoint, { signal });
    warningSink.push(...mergeWarnings(response.meta?.warnings));
    rows.push(...responseData(response, true, endpoint));
    const reportedPages = response.meta?.pagination?.total_pages;
    totalPages = Number.isInteger(reportedPages) && reportedPages > 0
      ? reportedPages
      : page;
    page += 1;
  } while (page <= totalPages);

  return rows;
}

function asMetadata(value) {
  return isRecord(value) ? value : {};
}

function hasValue(value) {
  return typeof value === 'string' && value.trim().length > 0;
}

function normalizeNodeStatus(status) {
  const normalized = String(status ?? '').toUpperCase();
  if (normalized === 'UP') return 'UP';
  if (normalized === 'DOWN') return 'DOWN';
  return 'UNKNOWN';
}

export function getEnvironmentKind(environment, nodes = []) {
  if (environment.type === 'CLOUD') return 'cloud';

  const metadata = asMetadata(environment.metadata);
  if (
    hasValue(metadata.dc)
    || hasValue(metadata.site)
    || hasValue(metadata.rack)
    || nodes.some((node) => hasValue(node.dc) || hasValue(node.rack))
  ) {
    return 'dc';
  }

  if (
    String(environment.name ?? '').toLowerCase().includes('local')
    || String(metadata.kind ?? '').toLowerCase() === 'local'
  ) {
    return 'local';
  }

  return 'other';
}

export function getEnvironmentStatus(nodes) {
  if (!nodes.length) return 'UNKNOWN';
  const counts = nodes.reduce((result, node) => {
    const status = normalizeNodeStatus(node.status);
    result[status] += 1;
    return result;
  }, { UP: 0, DOWN: 0, UNKNOWN: 0 });

  if (counts.DOWN === nodes.length) return 'DOWN';
  if (counts.DOWN > 0 || (counts.UP > 0 && counts.UNKNOWN > 0)) return 'WARNING';
  if (counts.UNKNOWN === nodes.length) return 'UNKNOWN';
  return 'UP';
}

function groupingPaths(grouping) {
  const paths = new Map();
  const groups = Array.isArray(grouping?.groups) ? grouping.groups : [];

  for (const group of groups) {
    const isCloud = grouping.group_by === 'provider_region';
    const parent = isCloud ? group.provider : group.dc;
    const children = isCloud ? group.regions : group.racks;
    for (const child of Array.isArray(children) ? children : []) {
      const leaf = isCloud ? child.region : child.rack;
      for (const node of Array.isArray(child.nodes) ? child.nodes : []) {
        paths.set(node.id, { parent, leaf });
      }
    }
  }

  return paths;
}

function mergeWarnings(...warningLists) {
  return warningLists.flatMap((items) => (
    Array.isArray(items)
      ? items.filter((item) => isRecord(item) && typeof item.message === 'string')
      : []
  ));
}

export function normalizeEnvironmentInventory({
  environments,
  detailsById = {},
  nodesByEnvironmentId = {},
  detailsByNodeId = {},
  servicesByNodeId = {},
  groupingsByEnvironmentId = {},
  warningsByEnvironmentId = {},
}) {
  return environments.map((summary) => {
    const detail = detailsById[summary.id] ?? summary;
    const metadata = asMetadata(detail.metadata);
    const records = nodesByEnvironmentId[summary.id] ?? [];
    const paths = groupingPaths(groupingsByEnvironmentId[summary.id]);
    const nodes = records.map((record) => {
      const full = detailsByNodeId[record.id] ?? record;
      const nodeMetadata = asMetadata(full.metadata);
      const grouping = paths.get(record.id) ?? {};
      return {
        id: record.id,
        nodeId: record.node_id ?? record.hostname ?? record.id,
        hostname: record.hostname ?? record.node_id ?? 'Unnamed node',
        status: normalizeNodeStatus(record.status),
        environmentId: summary.id,
        provider: record.provider ?? grouping.parent ?? metadata.provider ?? null,
        region: record.region ?? (grouping.leaf && groupingsByEnvironmentId[summary.id]?.group_by === 'provider_region'
          ? grouping.leaf
          : null) ?? metadata.region ?? null,
        zone: nodeMetadata.zone ?? record.zone ?? metadata.zone ?? null,
        site: record.dc ?? metadata.dc ?? metadata.site ?? grouping.parent ?? null,
        room: nodeMetadata.room ?? record.room ?? metadata.room ?? null,
        rack: record.rack ?? (groupingsByEnvironmentId[summary.id]?.group_by === 'dc_rack'
          ? grouping.leaf
          : null) ?? nodeMetadata.rack ?? null,
        ipAddress: record.ip_address ?? null,
        osInfo: full.os_info ?? nodeMetadata.os_info ?? null,
        lastSeenAt: record.last_seen_at ?? null,
        services: servicesByNodeId[record.id] ?? [],
      };
    });
    const kind = getEnvironmentKind({ ...detail, metadata }, nodes);

    return {
      id: summary.id,
      name: detail.name ?? summary.name ?? 'Unnamed environment',
      type: detail.type ?? summary.type ?? 'UNKNOWN',
      kind,
      description: detail.description ?? summary.description ?? '',
      metadata,
      nodes,
      nodeCounts: {
        total: nodes.length,
        up: nodes.filter((node) => node.status === 'UP').length,
        down: nodes.filter((node) => node.status === 'DOWN').length,
        unknown: nodes.filter((node) => node.status === 'UNKNOWN').length,
      },
      status: getEnvironmentStatus(nodes),
      warnings: warningsByEnvironmentId[summary.id] ?? [],
      isDemo: false,
    };
  });
}

function buildDemoEnvironments() {
  const configurations = [
    {
      id: 'demo-local',
      name: 'Local',
      type: 'ON_PREM',
      kind: 'local',
      description: 'Local monitoring VM in the Docker Compose lab.',
    },
    {
      id: 'demo-cloud',
      name: 'Cloud Simulation',
      type: 'CLOUD',
      kind: 'cloud',
      description: 'Two logical cloud instances represented in the local lab.',
    },
    {
      id: 'demo-dc',
      name: 'Data Center',
      type: 'ON_PREM',
      kind: 'dc',
      description: 'Two simulated nodes grouped by data-center rack metadata.',
    },
  ];

  return configurations.map((configuration) => {
    const hosts = HOSTS.filter((host) => host.environment === configuration.kind);
    const nodes = hosts.map((host) => ({
      id: host.id,
      nodeId: host.node_id,
      hostname: host.id,
      status: normalizeNodeStatus(host.state),
      environmentId: configuration.id,
      provider: host.provider ?? null,
      region: host.region ?? null,
      zone: host.zone ?? null,
      site: host.dc ?? host.site ?? null,
      room: host.room ?? null,
      rack: host.rack ?? null,
      ipAddress: host.ip ?? null,
      osInfo: null,
      lastSeenAt: null,
      services: SERVICES
        .filter((service) => service.host === host.id)
        .map((service) => ({
          id: service.id,
          name: service.name,
          status: service.state,
        })),
    }));

    return {
      ...configuration,
      metadata: {},
      nodes,
      nodeCounts: {
        total: nodes.length,
        up: nodes.filter((node) => node.status === 'UP').length,
        down: nodes.filter((node) => node.status === 'DOWN').length,
        unknown: nodes.filter((node) => node.status === 'UNKNOWN').length,
      },
      status: getEnvironmentStatus(nodes),
      warnings: [],
      isDemo: true,
    };
  });
}

export async function loadEnvironmentTopology({
  client = apiClient,
  baseUrl = API_BASE_URL,
  signal,
} = {}) {
  if (!String(baseUrl).trim()) {
    return { source: 'demo', environments: buildDemoEnvironments(), warnings: [] };
  }

  const environmentListWarnings = [];
  const environmentSummaries = await fetchEnvironmentCollection(
    client,
    '/environments?sort=name',
    signal,
    environmentListWarnings,
  );
  const environments = await Promise.all(environmentSummaries.map(async (summary) => {
    const inventoryWarnings = [];
    const [detailResponse, nodeRecords] = await Promise.all([
      client.request(`/environments/${encodeURIComponent(summary.id)}`, { signal }),
      fetchEnvironmentCollection(
        client,
        `/nodes?environment_id=${encodeURIComponent(summary.id)}&sort=node_id`,
        signal,
        inventoryWarnings,
      ),
    ]);
    const detail = detailResponse?.data;
    if (!isRecord(detail)) {
      throw new ApiError(`Unexpected environment detail for ${summary.name}.`, {
        code: 'INVALID_API_RESPONSE',
      });
    }

    const kind = getEnvironmentKind({ ...summary, ...detail }, nodeRecords);
    const groupBy = kind === 'cloud' ? 'provider_region' : 'dc_rack';
    const [groupingResponse, nodeDetails] = await Promise.all([
      nodeRecords.length
        ? client.request(
          `/nodes/grouped?environment_id=${encodeURIComponent(summary.id)}&group_by=${groupBy}`,
          { signal },
        )
        : Promise.resolve({ data: { group_by: groupBy, groups: [] } }),
      Promise.all(nodeRecords.map(async (node) => {
        const serviceWarnings = [];
        const [detailResult, serviceRecords] = await Promise.all([
          client.request(`/nodes/${encodeURIComponent(node.id)}`, { signal }),
          fetchEnvironmentCollection(
            client,
            `/nodes/${encodeURIComponent(node.id)}/services?sort=name`,
            signal,
            serviceWarnings,
          ).catch((error) => ({ error })),
        ]);
        if (!isRecord(detailResult?.data)) {
          throw new ApiError(`Unexpected node detail for ${node.node_id}.`, {
            code: 'INVALID_API_RESPONSE',
          });
        }
        return {
          node,
          detail: detailResult.data,
          services: Array.isArray(serviceRecords)
            ? serviceRecords
            : [],
          serviceError: serviceRecords?.error,
          serviceWarnings,
        };
      })),
    ]);

    const serviceWarnings = nodeDetails.flatMap(({ node, serviceError }) => (
      serviceError
        ? [{
          code: serviceError.code ?? 'SERVICE_ASSOCIATION_UNAVAILABLE',
          message: `Could not load related services for ${node.node_id}: ${serviceError.message}`,
        }]
        : []
    ));
    const apiWarnings = nodeDetails.flatMap(({ serviceWarnings: serviceApiWarnings }) => serviceApiWarnings);
    const warnings = mergeWarnings(
      inventoryWarnings,
      detailResponse.meta?.warnings,
      groupingResponse.meta?.warnings,
      ...nodeDetails.map(({ detail: nodeDetail }) => nodeDetail.meta?.warnings),
      apiWarnings,
      serviceWarnings,
    );

    return {
      summary,
      detail,
      nodeRecords,
      nodeDetails,
      grouping: groupingResponse?.data,
      warnings,
    };
  }));

  const detailById = Object.fromEntries(environments.map(({ summary, detail }) => [summary.id, detail]));
  const nodesByEnvironmentId = Object.fromEntries(environments.map(({ summary, nodeRecords }) => [summary.id, nodeRecords]));
  const detailsByNodeId = Object.fromEntries(environments.flatMap(({ nodeDetails }) => (
    nodeDetails.map(({ node, detail }) => [node.id, detail])
  )));
  const servicesByNodeId = Object.fromEntries(environments.flatMap(({ nodeDetails }) => (
    nodeDetails.map(({ node, services }) => [node.id, services.map((service) => ({
      id: service.id,
      name: service.name,
      status: service.status,
    }))])
  )));
  const groupingsByEnvironmentId = Object.fromEntries(environments.map(({ summary, grouping }) => [summary.id, grouping]));
  const warningsByEnvironmentId = Object.fromEntries(environments.map(({ summary, warnings }) => [summary.id, warnings]));

  const result = normalizeEnvironmentInventory({
    environments: environmentSummaries,
    detailsById: detailById,
    nodesByEnvironmentId,
    detailsByNodeId,
    servicesByNodeId,
    groupingsByEnvironmentId,
    warningsByEnvironmentId,
  });

  return {
    source: 'api',
    environments: result,
    warnings: [
      ...environmentListWarnings,
      ...result.flatMap((environment) => environment.warnings),
    ],
  };
}

export const ENVIRONMENT_KIND_OPTIONS = [
  { value: 'all', label: 'All Environments' },
  { value: 'local', label: 'Local' },
  { value: 'cloud', label: 'Cloud Simulation' },
  { value: 'dc', label: 'Data Center' },
];

export function isEnvironmentKind(value) {
  return value === 'all' || ENVIRONMENT_KINDS.includes(value);
}
