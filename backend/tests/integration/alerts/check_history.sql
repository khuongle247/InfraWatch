SELECT
    id, fingerprint, alertname, severity, status, starts_at, ends_at,
    ends_at - starts_at AS duration
FROM alert_history
WHERE fingerprint = 'a1b2c3d4e5f67890'
  AND starts_at = '2026-12-23T02:00:00Z';
