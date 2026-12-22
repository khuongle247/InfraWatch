import { useCallback, useEffect, useState } from 'react';
import { loadEnvironmentTopology } from '../services/environmentService.js';

export default function useEnvironmentTopology() {
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState({ status: 'loading', data: null, error: null });

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading', data: null, error: null });

    loadEnvironmentTopology({ signal: controller.signal })
      .then((data) => {
        setState({ status: 'success', data, error: null });
      })
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        setState({ status: 'error', data: null, error });
      });

    return () => controller.abort();
  }, [revision]);

  const reload = useCallback(() => setRevision((value) => value + 1), []);

  return { ...state, reload };
}
