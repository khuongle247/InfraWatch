import {
  fetchEnvironmentCollection,
  getEnvironmentKind,
} from './environmentService.js';
import { API_BASE_URL, apiClient, ApiError } from './apiClient.js';

const COUNT_FIELDS = {
  nodes: ['total', 'up', 'down', 'unknown'],
  containers: ['total', 'running', 'exited', 'unknown'],
  services: ['total', 'up', 'down', 'degraded', 'unknown'],
  alerts: ['firing', 'critical', 'warning', 'info', 'inhibited'],
  incidents: ['open', 'detected', 'acknowledged', 'investigating'],
};
const RESOURCE_FIELDS = ['cpu_usage_percent', 'memory_usage_percent', 'disk_usage_percent'];
const DATA_SOURCE_NAMES = ['postgresql', 'prometheus', 'alertmanager'];
const ENVIRONMENT_KINDS = new Set(['local', 'cloud', 'dc']);

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function invalidResponse(endpoint, detail = '') {
  return new ApiError(
    `Unexpected response from ${endpoint}${detail ? `: ${detail}` : '.'}`,
    { code: 'INVALID_API_RESPONSE' },
  );
}

function validateCountGroup(value, fields, name) {
  if (value === null) return null;
  if (!isRecord(value) || fields.some((field) => (
    !Number.isInteger(value[field]) || value[field] < 0
  ))) {
    throw invalidResponse('/monitoring/overview', `invalid ${name} counts`);
  }
  return Object.fromEntries(fields.map((field) => [field, value[field]]));
}

function validateResources(value) {
  if (value === null) return null;
  if (!isRecord(value) || RESOURCE_FIELDS.some((field) => (
    value[field] !== null && (typeof value[field] !== 'number' || !Number.isFinite(value[field]))
  ))) {
    throw invalidResponse('/monitoring/overview', 'invalid average resource usage');
  }
  return Object.fromEntries(RESOURCE_FIELDS.map((field) => [field, value[field]]));
}

function validateDataSources(value) {
  if (!isRecord(value)) throw invalidResponse('/monitoring/overview', 'missing data_sources');
  return Object.fromEntries(DATA_SOURCE_NAMES.map((name) => {
    const source = value[name];
    if (
      !isRecord(source)
      || !['UP', 'DOWN'].includes(source.status)
      || !Number.isInteger(source.latency_ms)
      || source.latency_ms < 0
      || (source.error !== null && typeof source.error !== 'string')
    ) {
      throw invalidResponse('/monitoring/overview', `invalid ${name} health`);
    }
    return [name, {
      status: source.status,
      latency_ms: source.latency_ms,
      error: source.error,
    }];
  }));
}

export function normalizeMonitoringOverview(response) {
  if (!isRecord(response) || !isRecord(response.data)) {
    throw invalidResponse('/monitoring/overview', 'missing data object');
  }
  const data = response.data;
  const overview = {};

  for (const [name, fields] of Object.entries(COUNT_FIELDS)) {
    overview[name] = validateCountGroup(data[name], fields, name);
  }
  overview.avg_resource_usage = validateResources(data.avg_resource_usage);
  overview.data_sources = validateDataSources(data.data_sources);

  const warnings = response.meta?.warnings;
  if (warnings !== undefined && warnings !== null && (
    !Array.isArray(warnings)
    || warnings.some((warning) => (
      !isRecord(warning)
      || typeof warning.code !== 'string'
      || typeof warning.message !== 'string'
    ))
  )) {
    throw invalidResponse('/monitoring/overview', 'invalid warnings');
  }

  return {
    overview,
    warnings: warnings ?? [],
  };
}

export async function resolveMonitoringEnvironmentId(client, kind, signal) {
  const environments = await fetchEnvironmentCollection(
    client,
    '/environments?sort=name',
    signal,
  );
  const matches = [];

  for (const summary of environments) {
    let environment = summary;
    let resolvedKind = getEnvironmentKind(environment);
    if (resolvedKind !== kind && summary.type !== 'ON_PREM') continue;

    if (resolvedKind !== kind) {
      const detailResponse = await client.request(
        `/environments/${encodeURIComponent(summary.id)}`,
        { signal },
      );
      if (!isRecord(detailResponse?.data)) {
        throw invalidResponse(`/environments/${summary.id}`, 'expected an environment object');
      }
      environment = { ...summary, ...detailResponse.data };
      resolvedKind = getEnvironmentKind(environment);
    }

    if (resolvedKind !== kind && resolvedKind === 'other') {
      const nodes = await fetchEnvironmentCollection(
        client,
        `/nodes?environment_id=${encodeURIComponent(summary.id)}&sort=node_id`,
        signal,
      );
      resolvedKind = getEnvironmentKind(environment, nodes);
    }

    if (resolvedKind === kind) matches.push(summary.id);
  }

  if (matches.length === 0) {
    throw new ApiError(`No Backend environment is classified as "${kind}".`, {
      code: 'ENVIRONMENT_NOT_FOUND',
    });
  }
  if (matches.length > 1) {
    throw new ApiError(`More than one Backend environment is classified as "${kind}".`, {
      code: 'ENVIRONMENT_AMBIGUOUS',
    });
  }
  return matches[0];
}

export async function loadMonitoringOverview({
  client = apiClient,
  baseUrl = API_BASE_URL,
  environment = 'all',
  signal,
} = {}) {
  if (!String(baseUrl).trim()) {
    throw new ApiError('VITE_API_BASE_URL is not configured.', {
      code: 'API_NOT_CONFIGURED',
    });
  }
  if (environment !== 'all' && !ENVIRONMENT_KINDS.has(environment)) {
    throw new TypeError(`Unsupported environment filter "${environment}".`);
  }

  const query = environment === 'all'
    ? ''
    : `?environment_id=${encodeURIComponent(await resolveMonitoringEnvironmentId(client, environment, signal))}`;
  const response = await client.request(`/monitoring/overview${query}`, { signal });
  return normalizeMonitoringOverview(response);
}
