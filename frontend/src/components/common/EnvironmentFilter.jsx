import React from 'react';
import { ENVIRONMENT_OPTIONS } from '../../utils/environments.js';
import { useEnvironmentFilter } from '../../contexts/EnvironmentFilterContext.jsx';

export default function EnvironmentFilter() {
  const { environment, setEnvironment } = useEnvironmentFilter();

  return (
    <label className="iw-environment-picker">
      <span>Môi trường</span>
      <select
        aria-label="Lọc dashboard theo môi trường"
        value={environment}
        onChange={(event) => setEnvironment(event.target.value)}
      >
        {ENVIRONMENT_OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    </label>
  );
}
