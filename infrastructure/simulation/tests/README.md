# InfraWatch Simulation Tests

This directory contains unit tests for the simulation exporter and datasets, plus
an opt-in integration test that checks replay metrics against live Prometheus
alerting rules.

## Unit tests

Run the exporter, baseline, and dataset-builder tests from the repository root:

```powershell
python -m unittest discover -s infrastructure/simulation/tests -p "test_*.py" -v
```

These tests do not require Docker or a running monitoring stack.

## Replay alert integration test

`infrastructure/simulation/tests/integration/test_replay_alerts.py` verifies the
live path from replay exporter to Prometheus: a bounded fault overlay must make
the corresponding alert fire, and stopping the overlay must clear it when the
underlying replay data is not itself alerting.

This is an integration/E2E test, not a unit test. The Docker Compose stack from
`docker-compose.yml` and `docker-compose.simulation.yml` must be running. Enable
the test explicitly in PowerShell:

```powershell
$previousPrometheusUrl = $env:PROMETHEUS_URL
$previousReplayE2E = $env:RUN_SIMULATION_REPLAY_ALERT_E2E
$env:PROMETHEUS_URL = "http://localhost:9090"
$env:RUN_SIMULATION_REPLAY_ALERT_E2E = "1"
python -m pytest -o addopts="" -m simulation_e2e infrastructure/simulation/tests/integration/test_replay_alerts.py
if ($null -eq $previousReplayE2E) { Remove-Item Env:RUN_SIMULATION_REPLAY_ALERT_E2E } else { $env:RUN_SIMULATION_REPLAY_ALERT_E2E = $previousReplayE2E }
if ($null -eq $previousPrometheusUrl) { Remove-Item Env:PROMETHEUS_URL } else { $env:PROMETHEUS_URL = $previousPrometheusUrl }
```

The test intentionally injects faults and may cause Alertmanager to send
notifications. It does not verify Telegram delivery. If an alert is already
pending or firing for a target, that case is skipped to avoid a false positive.
DC log-error, fatal, and anomaly alerts may legitimately remain firing because
of anomalous BGL replay buckets; for those cases the test verifies that the
fault overlay is stopped without requiring the alert to disappear.
