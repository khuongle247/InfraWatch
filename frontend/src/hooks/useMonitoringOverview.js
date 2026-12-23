import { useCallback, useEffect, useReducer, useState } from 'react';
import { loadMonitoringOverview } from '../services/monitoringOverviewService.js';

export const initialMonitoringOverviewState = {
  status: 'loading',
  data: null,
  warnings: [],
  error: null,
};

export function monitoringOverviewReducer(state, action) {
  if (action.type === 'loading') {
    return initialMonitoringOverviewState;
  }
  if (action.type === 'success') {
    return {
      status: 'success',
      data: action.data.overview,
      warnings: action.data.warnings,
      error: null,
    };
  }
  if (action.type === 'error') {
    return {
      status: 'error',
      data: null,
      warnings: [],
      error: action.error,
    };
  }
  return state;
}

export default function useMonitoringOverview(environment = 'all') {
  const [revision, setRevision] = useState(0);
  const [state, dispatch] = useReducer(
    monitoringOverviewReducer,
    initialMonitoringOverviewState,
  );

  useEffect(() => {
    const controller = new AbortController();
    dispatch({ type: 'loading' });

    loadMonitoringOverview({ environment, signal: controller.signal })
      .then((data) => dispatch({ type: 'success', data }))
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        dispatch({ type: 'error', error });
      });

    return () => controller.abort();
  }, [environment, revision]);

  const reload = useCallback(() => setRevision((value) => value + 1), []);

  return { ...state, reload };
}
