const KNOWN_STATUSES = new Set([
  'UP',
  'DOWN',
  'UNKNOWN',
  'HEALTHY',
  'WARNING',
  'CRITICAL',
  'UNAVAILABLE',
  'RUNNING',
  'EXITED',
  'PAUSED',
  'RESTARTING',
  'DEAD',
  'DEGRADED',
  'FIRING',
  'INHIBITED',
  'SUPPRESSED',
  'RESOLVED',
]);

const SEVERITIES = new Set(['CRITICAL', 'WARNING', 'INFO']);

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function optionalString(value) {
  return typeof value === 'string' && value.trim() ? value.trim() : null;
}

function optionalIdentifier(value) {
  return optionalString(value);
}

function optionalNumber(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function optionalCount(value) {
  return Number.isInteger(value) && value >= 0 ? value : null;
}

function stringMap(value) {
  if (!isRecord(value)) return {};
  return Object.fromEntries(
    Object.entries(value).filter(([, item]) => typeof item === 'string'),
  );
}

function normalizeRelationshipList(value, normalize) {
  return Array.isArray(value)
    ? value.filter(isRecord).map(normalize)
    : null;
}

export function normalizeDashboardStatus(value) {
  const status = optionalString(value)?.toUpperCase();
  return status && KNOWN_STATUSES.has(status) ? status : 'UNKNOWN';
}

function statusFrom(values, value) {
  const status = normalizeDashboardStatus(value);
  return values.includes(status) ? status : 'UNKNOWN';
}

export function normalizeDashboardSeverity(value) {
  const severity = optionalString(value)?.toUpperCase();
  return severity && SEVERITIES.has(severity) ? severity : 'UNKNOWN';
}

export function normalizeDashboardTimestamp(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  const timestamp = new Date(value);
  return Number.isNaN(timestamp.getTime()) ? null : timestamp.toISOString();
}

function normalizeMetricObject(value, fields) {
  if (!isRecord(value)) return null;
  return {
    ...Object.fromEntries(fields.map((field) => [field, optionalNumber(value[field])])),
    collectedAt: normalizeDashboardTimestamp(value.collected_at),
  };
}

function normalizeNodeCounts(value) {
  if (!isRecord(value)) return null;
  const counts = {
    total: optionalCount(value.total),
    up: optionalCount(value.up),
    down: optionalCount(value.down),
    unknown: optionalCount(value.unknown),
  };
  return Object.values(counts).every((count) => count !== null) ? counts : null;
}

function statusFromCounts(counts) {
  if (!counts || counts.total !== counts.up + counts.down + counts.unknown || counts.total === 0) {
    return 'UNKNOWN';
  }
  if (counts.down === counts.total) return 'DOWN';
  if (counts.down > 0 || (counts.up > 0 && counts.unknown > 0)) return 'WARNING';
  if (counts.unknown === counts.total) return 'UNKNOWN';
  return 'UP';
}

export function normalizeEnvironmentRecord(value) {
  const record = isRecord(value) ? value : {};
  const nodeCounts = normalizeNodeCounts(record.node_counts);
  const explicitStatus = optionalString(record.status);

  return {
    id: optionalIdentifier(record.id),
    name: optionalString(record.name) ?? 'Unnamed environment',
    type: ['CLOUD', 'ON_PREM'].includes(optionalString(record.type)?.toUpperCase())
      ? optionalString(record.type).toUpperCase()
      : 'UNKNOWN',
    status: explicitStatus
      ? statusFrom(['UP', 'DOWN', 'UNKNOWN', 'HEALTHY', 'WARNING', 'UNAVAILABLE'], explicitStatus)
      : statusFromCounts(nodeCounts),
    description: optionalString(record.description),
    metadata: isRecord(record.metadata) ? { ...record.metadata } : {},
    nodeCounts,
    createdAt: normalizeDashboardTimestamp(record.created_at),
    updatedAt: normalizeDashboardTimestamp(record.updated_at),
  };
}

export function normalizeNodeRecord(value) {
  const record = isRecord(value) ? value : {};
  const metrics = record.latest_metrics;

  return {
    id: optionalIdentifier(record.id),
    nodeId: optionalString(record.node_id),
    hostname: optionalString(record.hostname),
    ipAddress: optionalString(record.ip_address),
    environmentId: optionalIdentifier(record.environment_id),
    environmentType: ['CLOUD', 'ON_PREM'].includes(optionalString(record.env_type)?.toUpperCase())
      ? optionalString(record.env_type).toUpperCase()
      : null,
    status: statusFrom(['UP', 'DOWN', 'UNKNOWN'], record.status),
    provider: optionalString(record.provider),
    region: optionalString(record.region),
    dc: optionalString(record.dc),
    rack: optionalString(record.rack),
    osInfo: optionalString(record.os_info),
    lastSeenAt: normalizeDashboardTimestamp(record.last_seen_at),
    createdAt: normalizeDashboardTimestamp(record.created_at),
    updatedAt: normalizeDashboardTimestamp(record.updated_at),
    latestMetrics: metrics == null
      ? null
      : normalizeMetricObject(metrics, ['cpu_usage_percent', 'memory_usage_percent']),
    metadata: isRecord(record.metadata) ? { ...record.metadata } : {},
    labels: stringMap(record.labels),
    tags: Array.isArray(record.tags)
      ? record.tags.filter(isRecord).map((tag) => ({
        tagKey: optionalString(tag.tag_key),
        tagValue: optionalString(tag.tag_value),
      }))
      : [],
  };
}

export function normalizeContainerRecord(value) {
  const record = isRecord(value) ? value : {};
  const metrics = record.latest_metrics;

  return {
    id: optionalIdentifier(record.id),
    runtimeId: optionalString(record.runtime_id),
    name: optionalString(record.name) ?? 'Unnamed container',
    image: optionalString(record.image),
    nodeId: optionalIdentifier(record.node_id),
    environmentId: optionalIdentifier(record.environment_id),
    status: statusFrom(['RUNNING', 'EXITED', 'PAUSED', 'RESTARTING', 'DEAD', 'UNKNOWN'], record.status),
    startedAt: normalizeDashboardTimestamp(record.started_at),
    createdAt: normalizeDashboardTimestamp(record.created_at),
    updatedAt: normalizeDashboardTimestamp(record.updated_at),
    latestMetrics: metrics == null
      ? null
      : normalizeMetricObject(metrics, ['cpu_usage_percent', 'memory_usage_bytes']),
    node: isRecord(record.node) ? normalizeNodeRecord(record.node) : null,
  };
}

export function normalizeServiceRecord(value) {
  const record = isRecord(value) ? value : {};

  return {
    id: optionalIdentifier(record.id),
    name: optionalString(record.name) ?? 'Unnamed service',
    protocol: optionalString(record.protocol)?.toUpperCase() ?? null,
    endpointUrl: optionalString(record.endpoint_url),
    description: optionalString(record.description),
    environmentId: optionalIdentifier(record.environment_id),
    status: statusFrom(['UP', 'DOWN', 'DEGRADED', 'UNKNOWN'], record.status),
    isMonitored: typeof record.is_monitored === 'boolean' ? record.is_monitored : null,
    openAlertCount: optionalCount(record.open_alert_count),
    createdAt: normalizeDashboardTimestamp(record.created_at),
    updatedAt: normalizeDashboardTimestamp(record.updated_at),
    nodes: normalizeRelationshipList(record.nodes, normalizeNodeRecord),
    containers: normalizeRelationshipList(record.containers, normalizeContainerRecord),
    alerts: normalizeRelationshipList(record.alerts, normalizeAlertRecord),
  };
}

export function normalizeAlertRecord(value) {
  const record = isRecord(value) ? value : {};

  return {
    id: optionalIdentifier(record.fingerprint),
    fingerprint: optionalIdentifier(record.fingerprint),
    name: optionalString(record.alertname) ?? 'Unnamed alert',
    severity: normalizeDashboardSeverity(record.severity),
    state: statusFrom(
      ['FIRING', 'INHIBITED', 'SUPPRESSED', 'RESOLVED', 'UNKNOWN'],
      record.state ?? record.status,
    ),
    source: optionalString(record.instance),
    summary: optionalString(record.summary),
    description: optionalString(record.description),
    environmentId: optionalIdentifier(record.environment_id),
    nodeId: optionalIdentifier(record.node_id),
    serviceId: optionalIdentifier(record.service_id),
    startsAt: normalizeDashboardTimestamp(record.starts_at),
    updatedAt: normalizeDashboardTimestamp(record.updated_at),
    incidentId: optionalIdentifier(record.incident_id),
    inhibitedBy: Array.isArray(record.inhibited_by)
      ? record.inhibited_by.filter((item) => typeof item === 'string')
      : [],
    labels: stringMap(record.labels),
    annotations: stringMap(record.annotations),
  };
}

export function normalizeMonitoringRecord(resource, record) {
  const normalizers = {
    nodes: normalizeNodeRecord,
    containers: normalizeContainerRecord,
    services: normalizeServiceRecord,
    alerts: normalizeAlertRecord,
  };
  const normalize = normalizers[resource];
  if (!normalize) throw new TypeError(`Unsupported monitoring resource "${resource}".`);
  return normalize(record);
}
