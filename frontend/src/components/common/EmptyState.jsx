export function EmptyState({ title = 'No data yet', description, actionLabel, actionHref }) {
  return (
    <div className="state-panel state-empty">
      <span className="empty-illustration" aria-hidden="true">
        <span />
        <span />
        <span />
      </span>
      <h2>{title}</h2>
      {description && <p>{description}</p>}
      {actionLabel && actionHref && <a className="button button-primary" href={actionHref}>{actionLabel}</a>}
    </div>
  );
}
