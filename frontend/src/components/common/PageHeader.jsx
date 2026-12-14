export function PageHeader({ title, description, actions }) {
  return (
    <div className="page-header">
      <div>
        <p className="eyebrow">INFRAWATCH / MONITORING</p>
        <h1>{title}</h1>
        {description && <p className="page-description">{description}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}
