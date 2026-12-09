import { Button } from './Button.jsx';

export function ErrorState({ title = 'Unable to load data', message, onRetry }) {
  return (
    <div className="state-panel state-error" role="alert">
      <span className="state-icon" aria-hidden="true">!</span>
      <div>
        <h2>{title}</h2>
        <p>{message ?? 'Check your connection and try again.'}</p>
        {onRetry && <Button onClick={onRetry}>Try again</Button>}
      </div>
    </div>
  );
}
