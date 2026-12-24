import { API_BASE_URL, apiClient, ApiError } from './apiClient.js';
import { resolveMonitoringEnvironmentId } from './monitoringOverviewService.js';
import { normalizeMonitoringRecord } from '../utils/dashboardData.js';

const RESOURCES = {
  nodes: {
    path: '/nodes',
    sort: 'node_id',
    statuses: ['UP', 'DOWN', 'UNKNOWN'],
    searchLabel: 'node_id, hostname, ip_address',
  },
  containers: {
    path: '/containers',
    sort: 'name',
    statuses: ['RUNNING', 'EXITED', 'PAUSED', 'RESTARTING', 'DEAD', 'UNKNOWN'],
    searchLabel: 'name, image, runtime_id',
  },
  services: {
    path: '/services',
    sort: 'name',
    sorts: ['name', 'status', 'created_at'],
    statuses: ['UP', 'DOWN', 'DEGRADED', 'UNKNOWN'],
    protocols: ['HTTP', 'HTTPS', 'TCP', 'GRPC'],
    searchLabel: 'name, endpoint_url',
  },
  alerts: {
    path: '/alerts',
    sort: '-severity,-starts_at',
    statuses: ['FIRING', 'INHIBITED', 'SUPPRESSED'],
    severities: ['CRITICAL', 'WARNING', 'INFO'],
    searchLabel: 'alertname, summary, instance',
  },
};

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function invalidResponse(endpoint, detail) {
  return new ApiError(`Unexpected response from ${endpoint}: ${detail}`, {
    code: 'INVALID_API_RESPONSE',
  });
}

function appendWarnings(warnings, response, endpoint) {
  const items = response.meta?.warnings;
  if (items == null) return;
  if (!Array.isArray(items) || items.some((item) => (
    !isRecord(item) || typeof item.code !== 'string' || typeof item.message !== 'string'
  ))) {
    throw invalidResponse(endpoint, 'invalid warnings');
  }
  warnings.push(...items);
}

function buildEndpoint(resource, {
  environmentId,
  query,
  status,
  severity,
  protocol,
  sort,
  page,
  pageSize,
}) {
  const config = RESOURCES[resource];
  const resolvedSort = sort ?? config.sort;
  if (config.sorts && !config.sorts.includes(resolvedSort)) {
    throw new TypeError(`Unsupported ${resource} sort "${resolvedSort}".`);
  }
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    sort: resolvedSort,
  });
  if (environmentId) params.set('environment_id', environmentId);
  if (query.trim()) params.set('q', query.trim());
  if (status !== 'all') {
    if (!config.statuses.includes(status)) {
      throw new TypeError(`Unsupported ${resource} status "${status}".`);
    }
    params.set(resource === 'alerts' ? 'state' : 'status', status);
  }
  if (protocol !== 'all') {
    if (!config.protocols?.includes(protocol)) {
      throw new TypeError(`Unsupported ${resource} protocol "${protocol}".`);
    }
    params.set('protocol', protocol);
  }
  if (resource === 'alerts') {
    params.set('include_inhibited', 'true');
    if (severity !== 'all') {
      if (!config.severities.includes(severity)) {
        throw new TypeError(`Unsupported alert severity "${severity}".`);
      }
      params.set('severity', severity);
    }
  }
  return `${config.path}?${params.toString()}`;
}

export async function loadMonitoringInventory({
  resource,
  client = apiClient,
  baseUrl = API_BASE_URL,
  environment = 'all',
  query = '',
  status = 'all',
  severity = 'all',
  protocol = 'all',
  sort = null,
  page = 1,
  pageSize = 20,
  signal,
} = {}) {
  const config = RESOURCES[resource];
  if (!config) throw new TypeError(`Unsupported monitoring resource "${resource}".`);
  if (!String(baseUrl).trim()) {
    throw new ApiError('VITE_API_BASE_URL is not configured.', { code: 'API_NOT_CONFIGURED' });
  }
  if (!Number.isInteger(page) || page < 1 || !Number.isInteger(pageSize) || pageSize < 1 || pageSize > 100) {
    throw new TypeError('Page must be positive and pageSize must be between 1 and 100.');
  }

  const environmentId = environment === 'all'
    ? null
    : await resolveMonitoringEnvironmentId(client, environment, signal);
  const endpoint = buildEndpoint(resource, {
    environmentId,
    query: String(query),
    status,
    severity,
    protocol,
    sort,
    page,
    pageSize,
  });
  const response = await client.request(endpoint, { signal });
  if (!isRecord(response) || !Array.isArray(response.data)) {
    throw invalidResponse(endpoint, 'expected a data array');
  }
  const pagination = response.meta?.pagination;
  if (
    !isRecord(pagination)
    || !Number.isInteger(pagination.page)
    || !Number.isInteger(pagination.page_size)
    || !Number.isInteger(pagination.total_items)
    || !Number.isInteger(pagination.total_pages)
  ) {
    throw invalidResponse(endpoint, 'missing pagination metadata');
  }
  if (response.data.some((record) => !isRecord(record))) {
    throw invalidResponse(endpoint, 'expected resource objects');
  }

  const warnings = [];
  appendWarnings(warnings, response, endpoint);
  return {
    records: response.data.map((record) => normalizeMonitoringRecord(resource, record)),
    pagination,
    warnings,
  };
}

export async function loadMonitoringResourceDetail({
  resource,
  id,
  client = apiClient,
  signal,
} = {}) {
  if (!RESOURCES[resource] || typeof id !== 'string' || !id.trim()) {
    throw new TypeError('A supported resource and resource ID are required.');
  }
  const endpoint = `${RESOURCES[resource].path}/${encodeURIComponent(id)}`;
  const response = await client.request(endpoint, { signal });
  if (!isRecord(response) || !isRecord(response.data)) {
    throw invalidResponse(endpoint, 'expected a data object');
  }
  const warnings = [];
  appendWarnings(warnings, response, endpoint);
  return { record: normalizeMonitoringRecord(resource, response.data), warnings };
}

export function getMonitoringResourceConfig(resource) {
  return RESOURCES[resource] ?? null;
}
