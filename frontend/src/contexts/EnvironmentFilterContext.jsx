import React, { createContext, useContext, useMemo, useState } from 'react';

const EnvironmentFilterContext = createContext(null);

export function EnvironmentFilterProvider({ children, initialEnvironment = 'all' }) {
  const [environment, setEnvironment] = useState(initialEnvironment);
  const value = useMemo(() => ({ environment, setEnvironment }), [environment]);

  return (
    <EnvironmentFilterContext.Provider value={value}>
      {children}
    </EnvironmentFilterContext.Provider>
  );
}

export function useEnvironmentFilter() {
  const context = useContext(EnvironmentFilterContext);
  if (!context) {
    throw new Error('useEnvironmentFilter must be used within EnvironmentFilterProvider.');
  }
  return context;
}
