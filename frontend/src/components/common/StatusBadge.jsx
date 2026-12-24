import React from 'react';

const STATE_CLASSES = {
  UP: 'iw-state--up',
  HEALTHY: 'iw-state--up',
  DOWN: 'iw-state--down',
  UNKNOWN: 'iw-state--unknown',
  UNAVAILABLE: 'iw-state--unknown',
  DEGRADED: 'iw-state--degraded',
  Healthy: 'iw-state--up',
  Warning: 'iw-state--warning',
  Offline: 'iw-state--down',
  Running: 'iw-state--running',
  Stopped: 'iw-state--stopped',
  Critical: 'iw-state--critical',
  High: 'iw-state--high',
  Info: 'iw-state--info',
  Firing: 'iw-state--firing',
  FIRING: 'iw-state--firing',
  INHIBITED: 'iw-state--inhibited',
  SUPPRESSED: 'iw-state--suppressed',
  Acknowledged: 'iw-state--acknowledged',
  Resolved: 'iw-state--resolved',
  RESOLVED: 'iw-state--resolved',
  CRITICAL: 'iw-state--critical',
  WARNING: 'iw-state--warning',
  INFO: 'iw-state--info',
};

export default function StatusBadge({ state, children }) {
  const label = children || state;
  const stateClass = STATE_CLASSES[state] || '';

  return (
    <span className={`iw-state ${stateClass}`.trim()}>
      <i aria-hidden="true" />
      {label}
    </span>
  );
}
