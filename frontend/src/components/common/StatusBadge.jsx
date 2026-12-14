const statusTones = {
  foundation: 'badge-neutral',
  healthy: 'badge-success',
  up: 'badge-success',
  warning: 'badge-warning',
  critical: 'badge-danger',
  down: 'badge-danger',
  unknown: 'badge-neutral',
};

export function StatusBadge({ status = 'unknown', label }) {
  const tone = statusTones[String(status).toLowerCase()] ?? 'badge-neutral';

  return (
    <span className={`status-badge ${tone}`}>
      <span className="status-dot" aria-hidden="true" />
      {label ?? status}
    </span>
  );
}
