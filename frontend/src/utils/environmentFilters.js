import { getEnvironmentStatus } from '../services/environmentService.js';

function normalizeQuery(query) {
  return String(query ?? '').trim().toLowerCase();
}

function getEnvironmentSearchText(environment) {
  return [
    environment.name,
    environment.description,
    environment.type,
    environment.metadata.provider,
    environment.metadata.region,
    environment.metadata.dc,
  ].join(' ').toLowerCase();
}

function getNodeSearchText(node) {
  return [
    node.nodeId,
    node.hostname,
    node.ipAddress,
    node.provider,
    node.region,
    node.zone,
    node.site,
    node.room,
    node.rack,
    ...node.services.map((service) => service.name),
  ].join(' ').toLowerCase();
}

export function filterEnvironmentNodes(environment, query = '', status = 'all') {
  const normalizedQuery = normalizeQuery(query);
  const environmentMatches = normalizedQuery
    ? getEnvironmentSearchText(environment).includes(normalizedQuery)
    : false;

  return environment.nodes.filter((node) => {
    const searchMatches = !normalizedQuery
      || environmentMatches
      || getNodeSearchText(node).includes(normalizedQuery);
    const statusMatches = status === 'all'
      || status === 'WARNING'
      || node.status === status;
    return searchMatches && statusMatches;
  });
}

export function filterEnvironments(environments, kind = 'all', status = 'all', query = '') {
  const normalizedQuery = normalizeQuery(query);

  return environments.filter((environment) => {
    const kindMatches = kind === 'all' || environment.kind === kind;
    const statusMatches = status === 'all'
      || environment.status === status
      || environment.nodes.some((node) => node.status === status);
    const queryMatches = !normalizedQuery
      || getEnvironmentSearchText(environment).includes(normalizedQuery)
      || filterEnvironmentNodes(environment, normalizedQuery, 'all').length > 0;
    return kindMatches && statusMatches && queryMatches;
  });
}

export function filterEnvironmentInventory(environments, kind = 'all', status = 'all', query = '') {
  return filterEnvironments(environments, kind, status, query).map((environment) => {
    const nodes = filterEnvironmentNodes(environment, query, status);
    const nodeCounts = {
      total: nodes.length,
      up: nodes.filter((node) => node.status === 'UP').length,
      down: nodes.filter((node) => node.status === 'DOWN').length,
      unknown: nodes.filter((node) => node.status === 'UNKNOWN').length,
    };

    return {
      ...environment,
      nodes,
      nodeCounts,
      status: getEnvironmentStatus(nodes),
    };
  });
}
