import { useCallback, useEffect, useReducer, useState } from 'react';
import { API_BASE_URL } from '../services/apiClient.js';
import { loadMonitoringInventory } from '../services/monitoringInventoryService.js';

export const initialMonitoringInventoryState = {
  status: 'loading',
  data: null,
  error: null,
};

export function monitoringInventoryReducer(state, action) {
  if (action.type === 'disabled') {
    return { status: 'disabled', data: null, error: null };
  }
  if (action.type === 'loading') {
    return initialMonitoringInventoryState;
  }
  if (action.type === 'success') {
    return { status: 'success', data: action.data, error: null };
  }
  if (action.type === 'error') {
    return { status: 'error', data: null, error: action.error };
  }
  return state;
}

export default function useMonitoringInventory(resource, {
  environment = 'all',
  query = '',
  status = 'all',
  severity = 'all',
  protocol = 'all',
  sort = null,
  page = 1,
  pageSize = 20,
} = {}) {
  const [revision, setRevision] = useState(0);
  const [state, dispatch] = useReducer(
    monitoringInventoryReducer,
    initialMonitoringInventoryState,
  );
  const configured = Boolean(String(API_BASE_URL).trim());

  useEffect(() => {
    if (!configured) {
      dispatch({ type: 'disabled' });
      return undefined;
    }
    const controller = new AbortController();
    dispatch({ type: 'loading' });
    loadMonitoringInventory({
      resource,
      environment,
      query,
      status,
      severity,
      protocol,
      sort,
      page,
      pageSize,
      signal: controller.signal,
    })
      .then((data) => dispatch({ type: 'success', data }))
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        dispatch({ type: 'error', error });
      });

    return () => controller.abort();
  }, [configured, resource, environment, query, status, severity, protocol, sort, page, pageSize, revision]);

  const reload = useCallback(() => setRevision((value) => value + 1), []);
  return { ...state, configured, reload };
}
